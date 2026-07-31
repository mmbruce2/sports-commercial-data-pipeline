-- UNVERIFIED REFERENCE / NOT EXECUTED
-- Design-only Azure SQL / T-SQL MERGE example for the event current-state table.
-- This script has not been executed against Azure SQL and does not prove a deployment.
-- Strict rule: only a strictly newer source_updated_at may mutate current state.
-- Equal identical rows are accepted no-ops; equal changed or older rows are quarantined.

CREATE OR ALTER PROCEDURE analytics.apply_event_batch
    @batch_id NVARCHAR(128),
    @relative_path NVARCHAR(260),
    @source_sha256 CHAR(64),
    @declared_rows BIGINT
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;

    DECLARE @input_rows BIGINT;
    DECLARE @accepted_rows BIGINT;
    DECLARE @rejected_rows BIGINT;

    DECLARE @merge_actions TABLE
    (
        merge_action NVARCHAR(10) NOT NULL,
        event_id NVARCHAR(64) NOT NULL
    );

    BEGIN TRY
        BEGIN TRANSACTION;

        IF NOT EXISTS
        (
            SELECT 1
            FROM audit.etl_batch WITH (UPDLOCK, HOLDLOCK)
            WHERE batch_id = @batch_id
        )
        BEGIN
            THROW 51000, 'The audit.etl_batch row must exist before applying a file.', 1;
        END;

        SELECT @input_rows = COUNT_BIG(*)
        FROM stg.events
        WHERE batch_id = @batch_id;

        IF @input_rows <> @declared_rows
        BEGIN
            THROW 51001, 'Declared and observed event row counts do not match.', 1;
        END;

        IF EXISTS
        (
            SELECT event_id
            FROM stg.events
            WHERE batch_id = @batch_id
            GROUP BY event_id
            HAVING COUNT_BIG(*) > 1
        )
        BEGIN
            THROW 51002, 'A batch contains more than one staged row for an event_id.', 1;
        END;

        -- A failed retry replaces its prior event-level rejection evidence.
        DELETE FROM audit.etl_reject
        WHERE batch_id = @batch_id
          AND entity = N'events';

        -- Lock matching keys while classifying non-writable source rows.
        INSERT INTO audit.etl_reject
        (
            batch_id,
            entity,
            row_number,
            error_code,
            error_message,
            payload_json
        )
        SELECT
            source.batch_id,
            N'events',
            source.row_number,
            CASE
                WHEN source.source_updated_at = target.source_updated_at
                    THEN N'SOURCE_COLLISION'
                ELSE N'STALE_ROW'
            END,
            CASE
                WHEN source.source_updated_at = target.source_updated_at
                    THEN N'SOURCE_COLLISION: equal source_updated_at carries a different payload'
                ELSE CONCAT
                (
                    N'STALE_ROW: incoming ',
                    CONVERT(NVARCHAR(33), source.source_updated_at, 126),
                    N' predates current ',
                    CONVERT(NVARCHAR(33), target.source_updated_at, 126)
                )
            END,
            (
                SELECT
                    source.event_id,
                    source.event_name,
                    source.event_date,
                    source.venue_name,
                    source.market,
                    source.capacity,
                    source.source_updated_at,
                    source.source_row_hash
                FOR JSON PATH, WITHOUT_ARRAY_WRAPPER
            )
        FROM stg.events AS source
        INNER JOIN analytics.dim_event AS target WITH (UPDLOCK, HOLDLOCK)
            ON target.event_id = source.event_id
        WHERE source.batch_id = @batch_id
          AND
          (
              source.source_updated_at < target.source_updated_at
              OR
              (
                  source.source_updated_at = target.source_updated_at
                  AND source.source_row_hash <> target.source_row_hash
              )
          );

        SET @rejected_rows = @@ROWCOUNT;

        -- MERGE is required here as a reference example. HOLDLOCK keeps the
        -- classification and write decision serializable for the matched keys.
        MERGE analytics.dim_event WITH (HOLDLOCK) AS target
        USING
        (
            SELECT
                source.event_id,
                source.event_name,
                source.event_date,
                source.venue_name,
                source.market,
                source.capacity,
                source.source_updated_at,
                source.source_row_hash
            FROM stg.events AS source
            WHERE source.batch_id = @batch_id
              AND NOT EXISTS
              (
                  SELECT 1
                  FROM audit.etl_reject AS reject
                  WHERE reject.batch_id = source.batch_id
                    AND reject.entity = N'events'
                    AND reject.row_number = source.row_number
              )
        ) AS source
            ON target.event_id = source.event_id
        WHEN MATCHED
             AND source.source_updated_at > target.source_updated_at
            THEN UPDATE SET
                event_name = source.event_name,
                event_date = source.event_date,
                venue_name = source.venue_name,
                market = source.market,
                capacity = source.capacity,
                source_updated_at = source.source_updated_at,
                source_row_hash = source.source_row_hash
        WHEN NOT MATCHED BY TARGET
            THEN INSERT
            (
                event_id,
                event_name,
                event_date,
                venue_name,
                market,
                capacity,
                source_updated_at,
                source_row_hash
            )
            VALUES
            (
                source.event_id,
                source.event_name,
                source.event_date,
                source.venue_name,
                source.market,
                source.capacity,
                source.source_updated_at,
                source.source_row_hash
            )
        OUTPUT
            $action,
            inserted.event_id
        INTO @merge_actions (merge_action, event_id);

        -- Accepted includes inserts, strictly newer updates, and equal identical no-ops.
        SET @accepted_rows = @input_rows - @rejected_rows;

        MERGE audit.etl_file AS target
        USING
        (
            SELECT
                @batch_id AS batch_id,
                N'events' AS entity
        ) AS source
            ON target.batch_id = source.batch_id
           AND target.entity = source.entity
        WHEN MATCHED THEN
            UPDATE SET
                relative_path = @relative_path,
                sha256 = @source_sha256,
                declared_rows = @declared_rows,
                observed_rows = @input_rows,
                accepted_rows = @accepted_rows,
                rejected_rows = @rejected_rows,
                status = N'succeeded'
        WHEN NOT MATCHED BY TARGET THEN
            INSERT
            (
                batch_id,
                entity,
                relative_path,
                sha256,
                declared_rows,
                observed_rows,
                accepted_rows,
                rejected_rows,
                status
            )
            VALUES
            (
                @batch_id,
                N'events',
                @relative_path,
                @source_sha256,
                @declared_rows,
                @input_rows,
                @accepted_rows,
                @rejected_rows,
                N'succeeded'
            );

        COMMIT TRANSACTION;

        SELECT
            @batch_id AS batch_id,
            @input_rows AS input_rows,
            @accepted_rows AS accepted_rows,
            @rejected_rows AS rejected_rows,
            SUM(CASE WHEN merge_action = N'INSERT' THEN 1 ELSE 0 END) AS inserted_rows,
            SUM(CASE WHEN merge_action = N'UPDATE' THEN 1 ELSE 0 END) AS updated_rows,
            @accepted_rows - COUNT_BIG(*) AS noop_rows
        FROM @merge_actions;
    END TRY
    BEGIN CATCH
        IF XACT_STATE() <> 0
            ROLLBACK TRANSACTION;

        UPDATE audit.etl_batch
        SET
            status = N'failed',
            finished_at = SYSUTCDATETIME(),
            message = LEFT(ERROR_MESSAGE(), 1000)
        WHERE batch_id = @batch_id;

        THROW;
    END CATCH;
END;
GO

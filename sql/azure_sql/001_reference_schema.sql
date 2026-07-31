-- UNVERIFIED REFERENCE / NOT EXECUTED
-- Design-only Azure SQL / T-SQL translation of the local reference warehouse.
-- This script has not been executed against Azure SQL and does not prove a deployment.
-- Re-running creates missing schemas, tables, and indexes; it is not a migration system.

SET NOCOUNT ON;
SET XACT_ABORT ON;
GO

IF SCHEMA_ID(N'stg') IS NULL
    EXEC(N'CREATE SCHEMA stg AUTHORIZATION dbo;');
GO

IF SCHEMA_ID(N'analytics') IS NULL
    EXEC(N'CREATE SCHEMA analytics AUTHORIZATION dbo;');
GO

IF SCHEMA_ID(N'audit') IS NULL
    EXEC(N'CREATE SCHEMA audit AUTHORIZATION dbo;');
GO

IF OBJECT_ID(N'audit.etl_batch', N'U') IS NULL
BEGIN
    CREATE TABLE audit.etl_batch
    (
        batch_id NVARCHAR(128) NOT NULL,
        manifest_sha256 CHAR(64) NOT NULL,
        schema_version NVARCHAR(32) NOT NULL,
        status NVARCHAR(16) NOT NULL,
        started_at DATETIME2(3) NOT NULL,
        finished_at DATETIME2(3) NULL,
        input_rows BIGINT NOT NULL
            CONSTRAINT DF_audit_etl_batch_input_rows DEFAULT (0),
        accepted_rows BIGINT NOT NULL
            CONSTRAINT DF_audit_etl_batch_accepted_rows DEFAULT (0),
        rejected_rows BIGINT NOT NULL
            CONSTRAINT DF_audit_etl_batch_rejected_rows DEFAULT (0),
        message NVARCHAR(1000) NOT NULL
            CONSTRAINT DF_audit_etl_batch_message DEFAULT (N''),
        CONSTRAINT PK_audit_etl_batch PRIMARY KEY (batch_id),
        CONSTRAINT CK_audit_etl_batch_status
            CHECK (status IN (N'running', N'succeeded', N'failed')),
        CONSTRAINT CK_audit_etl_batch_manifest_sha
            CHECK (LEN(manifest_sha256) = 64),
        CONSTRAINT CK_audit_etl_batch_reconciliation
            CHECK
            (
                status <> N'succeeded'
                OR input_rows = accepted_rows + rejected_rows
            )
    );
END;
GO

IF OBJECT_ID(N'audit.etl_file', N'U') IS NULL
BEGIN
    CREATE TABLE audit.etl_file
    (
        batch_id NVARCHAR(128) NOT NULL,
        entity NVARCHAR(64) NOT NULL,
        relative_path NVARCHAR(260) NOT NULL,
        sha256 CHAR(64) NOT NULL,
        declared_rows BIGINT NOT NULL,
        observed_rows BIGINT NOT NULL,
        accepted_rows BIGINT NOT NULL,
        rejected_rows BIGINT NOT NULL,
        status NVARCHAR(16) NOT NULL,
        CONSTRAINT PK_audit_etl_file PRIMARY KEY (batch_id, entity),
        CONSTRAINT FK_audit_etl_file_batch
            FOREIGN KEY (batch_id) REFERENCES audit.etl_batch (batch_id),
        CONSTRAINT CK_audit_etl_file_status
            CHECK (status IN (N'succeeded', N'failed')),
        CONSTRAINT CK_audit_etl_file_sha CHECK (LEN(sha256) = 64),
        CONSTRAINT CK_audit_etl_file_nonnegative
            CHECK
            (
                declared_rows >= 0
                AND observed_rows >= 0
                AND accepted_rows >= 0
                AND rejected_rows >= 0
            ),
        CONSTRAINT CK_audit_etl_file_reconciliation
            CHECK (observed_rows = accepted_rows + rejected_rows)
    );
END;
GO

IF OBJECT_ID(N'audit.etl_reject', N'U') IS NULL
BEGIN
    CREATE TABLE audit.etl_reject
    (
        reject_id BIGINT IDENTITY(1, 1) NOT NULL,
        batch_id NVARCHAR(128) NOT NULL,
        entity NVARCHAR(64) NOT NULL,
        row_number BIGINT NOT NULL,
        error_code NVARCHAR(64) NOT NULL,
        error_message NVARCHAR(1000) NOT NULL,
        payload_json NVARCHAR(MAX) NOT NULL,
        rejected_at DATETIME2(3) NOT NULL
            CONSTRAINT DF_audit_etl_reject_rejected_at DEFAULT (SYSUTCDATETIME()),
        CONSTRAINT PK_audit_etl_reject PRIMARY KEY (reject_id),
        CONSTRAINT FK_audit_etl_reject_batch
            FOREIGN KEY (batch_id) REFERENCES audit.etl_batch (batch_id),
        CONSTRAINT CK_audit_etl_reject_row_number CHECK (row_number >= 2),
        CONSTRAINT CK_audit_etl_reject_payload_json CHECK (ISJSON(payload_json) = 1)
    );
END;
GO

IF NOT EXISTS
(
    SELECT 1
    FROM sys.indexes
    WHERE name = N'IX_audit_etl_reject_batch_entity'
      AND object_id = OBJECT_ID(N'audit.etl_reject')
)
BEGIN
    CREATE INDEX IX_audit_etl_reject_batch_entity
        ON audit.etl_reject (batch_id, entity, row_number);
END;
GO

IF OBJECT_ID(N'stg.events', N'U') IS NULL
BEGIN
    CREATE TABLE stg.events
    (
        batch_id NVARCHAR(128) NOT NULL,
        row_number BIGINT NOT NULL,
        event_id NVARCHAR(64) NOT NULL,
        event_name NVARCHAR(200) NOT NULL,
        event_date DATE NOT NULL,
        venue_name NVARCHAR(200) NOT NULL,
        market NVARCHAR(120) NOT NULL,
        capacity INT NOT NULL,
        source_updated_at DATETIME2(3) NOT NULL,
        source_row_hash CHAR(64) NOT NULL,
        CONSTRAINT PK_stg_events PRIMARY KEY (batch_id, row_number),
        CONSTRAINT CK_stg_events_row_number CHECK (row_number >= 2),
        CONSTRAINT CK_stg_events_capacity CHECK (capacity > 0),
        CONSTRAINT CK_stg_events_source_hash CHECK (LEN(source_row_hash) = 64)
    );
END;
GO

IF OBJECT_ID(N'stg.fans', N'U') IS NULL
BEGIN
    CREATE TABLE stg.fans
    (
        batch_id NVARCHAR(128) NOT NULL,
        row_number BIGINT NOT NULL,
        fan_id NVARCHAR(64) NOT NULL,
        fan_token NVARCHAR(64) NOT NULL,
        email_hash CHAR(64) NOT NULL,
        home_market NVARCHAR(120) NOT NULL,
        created_at DATETIME2(3) NOT NULL,
        source_updated_at DATETIME2(3) NOT NULL,
        source_row_hash CHAR(64) NOT NULL,
        CONSTRAINT PK_stg_fans PRIMARY KEY (batch_id, row_number),
        CONSTRAINT CK_stg_fans_row_number CHECK (row_number >= 2),
        CONSTRAINT CK_stg_fans_email_hash CHECK (LEN(email_hash) = 64),
        CONSTRAINT CK_stg_fans_source_hash CHECK (LEN(source_row_hash) = 64)
    );
END;
GO

IF OBJECT_ID(N'stg.campaigns', N'U') IS NULL
BEGIN
    CREATE TABLE stg.campaigns
    (
        batch_id NVARCHAR(128) NOT NULL,
        row_number BIGINT NOT NULL,
        campaign_id NVARCHAR(64) NOT NULL,
        campaign_name NVARCHAR(200) NOT NULL,
        channel NVARCHAR(16) NOT NULL,
        starts_at DATETIME2(3) NOT NULL,
        ends_at DATETIME2(3) NOT NULL,
        source_updated_at DATETIME2(3) NOT NULL,
        source_row_hash CHAR(64) NOT NULL,
        CONSTRAINT PK_stg_campaigns PRIMARY KEY (batch_id, row_number),
        CONSTRAINT CK_stg_campaigns_row_number CHECK (row_number >= 2),
        CONSTRAINT CK_stg_campaigns_channel
            CHECK (channel IN (N'email', N'sms', N'push', N'social')),
        CONSTRAINT CK_stg_campaigns_window CHECK (ends_at > starts_at),
        CONSTRAINT CK_stg_campaigns_source_hash CHECK (LEN(source_row_hash) = 64)
    );
END;
GO

IF OBJECT_ID(N'stg.consents', N'U') IS NULL
BEGIN
    CREATE TABLE stg.consents
    (
        batch_id NVARCHAR(128) NOT NULL,
        row_number BIGINT NOT NULL,
        consent_event_id NVARCHAR(64) NOT NULL,
        fan_id NVARCHAR(64) NOT NULL,
        channel NVARCHAR(16) NOT NULL,
        consent_status NVARCHAR(16) NOT NULL,
        effective_at DATETIME2(3) NOT NULL,
        source_updated_at DATETIME2(3) NOT NULL,
        source_row_hash CHAR(64) NOT NULL,
        CONSTRAINT PK_stg_consents PRIMARY KEY (batch_id, row_number),
        CONSTRAINT CK_stg_consents_row_number CHECK (row_number >= 2),
        CONSTRAINT CK_stg_consents_channel
            CHECK (channel IN (N'email', N'sms', N'push')),
        CONSTRAINT CK_stg_consents_status
            CHECK (consent_status IN (N'granted', N'revoked')),
        CONSTRAINT CK_stg_consents_source_hash CHECK (LEN(source_row_hash) = 64)
    );
END;
GO

IF OBJECT_ID(N'stg.ticket_orders', N'U') IS NULL
BEGIN
    CREATE TABLE stg.ticket_orders
    (
        batch_id NVARCHAR(128) NOT NULL,
        row_number BIGINT NOT NULL,
        order_id NVARCHAR(64) NOT NULL,
        fan_id NVARCHAR(64) NOT NULL,
        event_id NVARCHAR(64) NOT NULL,
        campaign_id NVARCHAR(64) NOT NULL,
        ordered_at DATETIME2(3) NOT NULL,
        quantity INT NOT NULL,
        unit_price_cents BIGINT NOT NULL,
        order_status NVARCHAR(16) NOT NULL,
        source_updated_at DATETIME2(3) NOT NULL,
        source_row_hash CHAR(64) NOT NULL,
        CONSTRAINT PK_stg_ticket_orders PRIMARY KEY (batch_id, row_number),
        CONSTRAINT CK_stg_ticket_orders_row_number CHECK (row_number >= 2),
        CONSTRAINT CK_stg_ticket_orders_quantity CHECK (quantity > 0),
        CONSTRAINT CK_stg_ticket_orders_price CHECK (unit_price_cents >= 0),
        CONSTRAINT CK_stg_ticket_orders_status
            CHECK (order_status IN (N'completed', N'refunded', N'cancelled')),
        CONSTRAINT CK_stg_ticket_orders_source_hash CHECK (LEN(source_row_hash) = 64)
    );
END;
GO

IF OBJECT_ID(N'stg.engagements', N'U') IS NULL
BEGIN
    CREATE TABLE stg.engagements
    (
        batch_id NVARCHAR(128) NOT NULL,
        row_number BIGINT NOT NULL,
        engagement_id NVARCHAR(64) NOT NULL,
        fan_id NVARCHAR(64) NOT NULL,
        campaign_id NVARCHAR(64) NOT NULL,
        event_type NVARCHAR(16) NOT NULL,
        occurred_at DATETIME2(3) NOT NULL,
        source_updated_at DATETIME2(3) NOT NULL,
        source_row_hash CHAR(64) NOT NULL,
        CONSTRAINT PK_stg_engagements PRIMARY KEY (batch_id, row_number),
        CONSTRAINT CK_stg_engagements_row_number CHECK (row_number >= 2),
        CONSTRAINT CK_stg_engagements_type
            CHECK (event_type IN (N'delivered', N'open', N'click', N'unsubscribe')),
        CONSTRAINT CK_stg_engagements_source_hash CHECK (LEN(source_row_hash) = 64)
    );
END;
GO

IF OBJECT_ID(N'analytics.dim_event', N'U') IS NULL
BEGIN
    CREATE TABLE analytics.dim_event
    (
        event_id NVARCHAR(64) NOT NULL,
        event_name NVARCHAR(200) NOT NULL,
        event_date DATE NOT NULL,
        venue_name NVARCHAR(200) NOT NULL,
        market NVARCHAR(120) NOT NULL,
        capacity INT NOT NULL,
        source_updated_at DATETIME2(3) NOT NULL,
        source_row_hash CHAR(64) NOT NULL,
        CONSTRAINT PK_analytics_dim_event PRIMARY KEY (event_id),
        CONSTRAINT CK_analytics_dim_event_capacity CHECK (capacity > 0),
        CONSTRAINT CK_analytics_dim_event_source_hash CHECK (LEN(source_row_hash) = 64)
    );
END;
GO

IF OBJECT_ID(N'analytics.dim_fan', N'U') IS NULL
BEGIN
    CREATE TABLE analytics.dim_fan
    (
        fan_id NVARCHAR(64) NOT NULL,
        fan_token NVARCHAR(64) NOT NULL,
        email_hash CHAR(64) NOT NULL,
        home_market NVARCHAR(120) NOT NULL,
        created_at DATETIME2(3) NOT NULL,
        source_updated_at DATETIME2(3) NOT NULL,
        source_row_hash CHAR(64) NOT NULL,
        CONSTRAINT PK_analytics_dim_fan PRIMARY KEY (fan_id),
        CONSTRAINT UQ_analytics_dim_fan_token UNIQUE (fan_token),
        CONSTRAINT CK_analytics_dim_fan_email_hash CHECK (LEN(email_hash) = 64),
        CONSTRAINT CK_analytics_dim_fan_source_hash CHECK (LEN(source_row_hash) = 64)
    );
END;
GO

IF OBJECT_ID(N'analytics.dim_campaign', N'U') IS NULL
BEGIN
    CREATE TABLE analytics.dim_campaign
    (
        campaign_id NVARCHAR(64) NOT NULL,
        campaign_name NVARCHAR(200) NOT NULL,
        channel NVARCHAR(16) NOT NULL,
        starts_at DATETIME2(3) NOT NULL,
        ends_at DATETIME2(3) NOT NULL,
        source_updated_at DATETIME2(3) NOT NULL,
        source_row_hash CHAR(64) NOT NULL,
        CONSTRAINT PK_analytics_dim_campaign PRIMARY KEY (campaign_id),
        CONSTRAINT CK_analytics_dim_campaign_channel
            CHECK (channel IN (N'email', N'sms', N'push', N'social')),
        CONSTRAINT CK_analytics_dim_campaign_window CHECK (ends_at > starts_at),
        CONSTRAINT CK_analytics_dim_campaign_source_hash
            CHECK (LEN(source_row_hash) = 64)
    );
END;
GO

IF OBJECT_ID(N'analytics.fact_consent_event', N'U') IS NULL
BEGIN
    CREATE TABLE analytics.fact_consent_event
    (
        consent_event_id NVARCHAR(64) NOT NULL,
        fan_id NVARCHAR(64) NOT NULL,
        channel NVARCHAR(16) NOT NULL,
        consent_status NVARCHAR(16) NOT NULL,
        effective_at DATETIME2(3) NOT NULL,
        source_updated_at DATETIME2(3) NOT NULL,
        source_row_hash CHAR(64) NOT NULL,
        CONSTRAINT PK_analytics_fact_consent_event PRIMARY KEY (consent_event_id),
        CONSTRAINT FK_analytics_fact_consent_event_fan
            FOREIGN KEY (fan_id) REFERENCES analytics.dim_fan (fan_id),
        CONSTRAINT CK_analytics_fact_consent_event_channel
            CHECK (channel IN (N'email', N'sms', N'push')),
        CONSTRAINT CK_analytics_fact_consent_event_status
            CHECK (consent_status IN (N'granted', N'revoked')),
        CONSTRAINT CK_analytics_fact_consent_event_source_hash
            CHECK (LEN(source_row_hash) = 64)
    );
END;
GO

IF OBJECT_ID(N'analytics.fact_ticket_order', N'U') IS NULL
BEGIN
    CREATE TABLE analytics.fact_ticket_order
    (
        order_id NVARCHAR(64) NOT NULL,
        fan_id NVARCHAR(64) NOT NULL,
        event_id NVARCHAR(64) NOT NULL,
        campaign_id NVARCHAR(64) NOT NULL,
        ordered_at DATETIME2(3) NOT NULL,
        quantity INT NOT NULL,
        unit_price_cents BIGINT NOT NULL,
        order_status NVARCHAR(16) NOT NULL,
        source_updated_at DATETIME2(3) NOT NULL,
        source_row_hash CHAR(64) NOT NULL,
        CONSTRAINT PK_analytics_fact_ticket_order PRIMARY KEY (order_id),
        CONSTRAINT FK_analytics_fact_ticket_order_fan
            FOREIGN KEY (fan_id) REFERENCES analytics.dim_fan (fan_id),
        CONSTRAINT FK_analytics_fact_ticket_order_event
            FOREIGN KEY (event_id) REFERENCES analytics.dim_event (event_id),
        CONSTRAINT FK_analytics_fact_ticket_order_campaign
            FOREIGN KEY (campaign_id) REFERENCES analytics.dim_campaign (campaign_id),
        CONSTRAINT CK_analytics_fact_ticket_order_quantity CHECK (quantity > 0),
        CONSTRAINT CK_analytics_fact_ticket_order_price CHECK (unit_price_cents >= 0),
        CONSTRAINT CK_analytics_fact_ticket_order_status
            CHECK (order_status IN (N'completed', N'refunded', N'cancelled')),
        CONSTRAINT CK_analytics_fact_ticket_order_source_hash
            CHECK (LEN(source_row_hash) = 64)
    );
END;
GO

IF OBJECT_ID(N'analytics.fact_engagement', N'U') IS NULL
BEGIN
    CREATE TABLE analytics.fact_engagement
    (
        engagement_id NVARCHAR(64) NOT NULL,
        fan_id NVARCHAR(64) NOT NULL,
        campaign_id NVARCHAR(64) NOT NULL,
        event_type NVARCHAR(16) NOT NULL,
        occurred_at DATETIME2(3) NOT NULL,
        source_updated_at DATETIME2(3) NOT NULL,
        source_row_hash CHAR(64) NOT NULL,
        CONSTRAINT PK_analytics_fact_engagement PRIMARY KEY (engagement_id),
        CONSTRAINT FK_analytics_fact_engagement_fan
            FOREIGN KEY (fan_id) REFERENCES analytics.dim_fan (fan_id),
        CONSTRAINT FK_analytics_fact_engagement_campaign
            FOREIGN KEY (campaign_id) REFERENCES analytics.dim_campaign (campaign_id),
        CONSTRAINT CK_analytics_fact_engagement_type
            CHECK (event_type IN (N'delivered', N'open', N'click', N'unsubscribe')),
        CONSTRAINT CK_analytics_fact_engagement_source_hash
            CHECK (LEN(source_row_hash) = 64)
    );
END;
GO

IF NOT EXISTS
(
    SELECT 1
    FROM sys.indexes
    WHERE name = N'IX_analytics_ticket_order_fan'
      AND object_id = OBJECT_ID(N'analytics.fact_ticket_order')
)
BEGIN
    CREATE INDEX IX_analytics_ticket_order_fan
        ON analytics.fact_ticket_order (fan_id);
END;
GO

IF NOT EXISTS
(
    SELECT 1
    FROM sys.indexes
    WHERE name = N'IX_analytics_ticket_order_event'
      AND object_id = OBJECT_ID(N'analytics.fact_ticket_order')
)
BEGIN
    CREATE INDEX IX_analytics_ticket_order_event
        ON analytics.fact_ticket_order (event_id);
END;
GO

IF NOT EXISTS
(
    SELECT 1
    FROM sys.indexes
    WHERE name = N'IX_analytics_ticket_order_campaign'
      AND object_id = OBJECT_ID(N'analytics.fact_ticket_order')
)
BEGIN
    CREATE INDEX IX_analytics_ticket_order_campaign
        ON analytics.fact_ticket_order (campaign_id);
END;
GO

IF NOT EXISTS
(
    SELECT 1
    FROM sys.indexes
    WHERE name = N'IX_analytics_engagement_campaign'
      AND object_id = OBJECT_ID(N'analytics.fact_engagement')
)
BEGIN
    CREATE INDEX IX_analytics_engagement_campaign
        ON analytics.fact_engagement (campaign_id);
END;
GO

IF NOT EXISTS
(
    SELECT 1
    FROM sys.indexes
    WHERE name = N'IX_analytics_consent_fan_channel'
      AND object_id = OBJECT_ID(N'analytics.fact_consent_event')
)
BEGIN
    CREATE INDEX IX_analytics_consent_fan_channel
        ON analytics.fact_consent_event (fan_id, channel, effective_at);
END;
GO

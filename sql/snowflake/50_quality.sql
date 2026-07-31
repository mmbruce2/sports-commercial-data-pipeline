-- Rebuilds the governed quality-results view, then returns read-only evidence.
-- Every returned PASSED value should be TRUE.

USE ROLE SYSADMIN;
USE WAREHOUSE SPORTS_PIPELINE_WH;
USE DATABASE SPORTS_COMMERCIAL_PORTFOLIO;

CREATE OR REPLACE SECURE VIEW ANALYTICS.QUALITY_RESULTS COPY GRANTS AS
WITH CHECKS AS (
    SELECT
        'azure_region' AS CHECK_NAME,
        IFF(CURRENT_REGION() ILIKE 'AZURE_%', 1, 0) AS OBSERVED,
        1 AS EXPECTED,
        'Snowflake account is hosted in a Microsoft Azure region' AS DETAIL
    UNION ALL
    SELECT
        'succeeded_batch_present',
        IFF(COUNT_IF(STATUS = 'succeeded') > 0, 1, 0),
        1,
        'At least one Snowflake batch completed'
    FROM AUDIT.ETL_BATCH
    UNION ALL
    SELECT
        'batch_reconciliation',
        COUNT_IF(
            STATUS = 'succeeded'
            AND INPUT_ROWS <> ACCEPTED_ROWS + REJECTED_ROWS
        ),
        0,
        'Successful batches reconcile input to accepted plus rejected'
    FROM AUDIT.ETL_BATCH
    UNION ALL
    SELECT
        'current_batch_reject_reconciliation',
        ABS(
            COALESCE((
                SELECT REJECTED_ROWS
                FROM AUDIT.ETL_BATCH
                WHERE BATCH_ID = 'batch_snowflake_smoke_003'
            ), -1)
            - (
                SELECT COUNT(DISTINCT ENTITY, SOURCE_ROW_ID)
                FROM AUDIT.ETL_REJECT
                WHERE BATCH_ID = 'batch_snowflake_smoke_003'
            )
        ),
        0,
        'Current smoke-batch rejects match distinct entity and physical-row identities'
    UNION ALL
    SELECT
        'current_batch_raw_row_identity',
        IFF(SUM(ROWS_SEEN) = 0, 1, 0) + SUM(INVALID_ROWS),
        0,
        'Current smoke input is nonempty and has one non-null per-entity physical row identity'
    FROM (
        SELECT
            COUNT(*) AS ROWS_SEEN,
            COUNT(*) - COUNT(DISTINCT RAW_ROW_ID) AS INVALID_ROWS
        FROM RAW.EVENTS
        WHERE LOAD_BATCH_ID = 'batch_snowflake_smoke_003'
        UNION ALL
        SELECT COUNT(*), COUNT(*) - COUNT(DISTINCT RAW_ROW_ID)
        FROM RAW.FANS
        WHERE LOAD_BATCH_ID = 'batch_snowflake_smoke_003'
        UNION ALL
        SELECT COUNT(*), COUNT(*) - COUNT(DISTINCT RAW_ROW_ID)
        FROM RAW.CAMPAIGNS
        WHERE LOAD_BATCH_ID = 'batch_snowflake_smoke_003'
        UNION ALL
        SELECT COUNT(*), COUNT(*) - COUNT(DISTINCT RAW_ROW_ID)
        FROM RAW.CONSENTS
        WHERE LOAD_BATCH_ID = 'batch_snowflake_smoke_003'
        UNION ALL
        SELECT COUNT(*), COUNT(*) - COUNT(DISTINCT RAW_ROW_ID)
        FROM RAW.TICKET_ORDERS
        WHERE LOAD_BATCH_ID = 'batch_snowflake_smoke_003'
        UNION ALL
        SELECT COUNT(*), COUNT(*) - COUNT(DISTINCT RAW_ROW_ID)
        FROM RAW.ENGAGEMENTS
        WHERE LOAD_BATCH_ID = 'batch_snowflake_smoke_003'
    )
    UNION ALL
    SELECT
        'orphan_ticket_fans',
        COUNT_IF(FAN.FAN_ID IS NULL),
        0,
        'Every order maps to a modeled fan'
    FROM SECURE.FACT_TICKET_ORDER AS ORDERS
    LEFT JOIN SECURE.DIM_FAN AS FAN ON FAN.FAN_ID = ORDERS.FAN_ID
    UNION ALL
    SELECT
        'orphan_ticket_events',
        COUNT_IF(EVENT.EVENT_ID IS NULL),
        0,
        'Every order maps to a modeled event'
    FROM SECURE.FACT_TICKET_ORDER AS ORDERS
    LEFT JOIN SECURE.DIM_EVENT AS EVENT ON EVENT.EVENT_ID = ORDERS.EVENT_ID
    UNION ALL
    SELECT
        'orphan_ticket_campaigns',
        COUNT_IF(CAMPAIGN.CAMPAIGN_ID IS NULL),
        0,
        'Every order maps to a modeled campaign'
    FROM SECURE.FACT_TICKET_ORDER AS ORDERS
    LEFT JOIN SECURE.DIM_CAMPAIGN AS CAMPAIGN
        ON CAMPAIGN.CAMPAIGN_ID = ORDERS.CAMPAIGN_ID
    UNION ALL
    SELECT
        'orphan_engagements',
        COUNT_IF(FAN.FAN_ID IS NULL OR CAMPAIGN.CAMPAIGN_ID IS NULL),
        0,
        'Every engagement maps to a fan and campaign'
    FROM SECURE.FACT_ENGAGEMENT AS ENGAGEMENT
    LEFT JOIN SECURE.DIM_FAN AS FAN ON FAN.FAN_ID = ENGAGEMENT.FAN_ID
    LEFT JOIN SECURE.DIM_CAMPAIGN AS CAMPAIGN
        ON CAMPAIGN.CAMPAIGN_ID = ENGAGEMENT.CAMPAIGN_ID
    UNION ALL
    SELECT
        'orphan_consents',
        COUNT_IF(FAN.FAN_ID IS NULL),
        0,
        'Every consent event maps to a modeled fan'
    FROM SECURE.FACT_CONSENT_EVENT AS CONSENT
    LEFT JOIN SECURE.DIM_FAN AS FAN ON FAN.FAN_ID = CONSENT.FAN_ID
    UNION ALL
    SELECT
        'invalid_order_values',
        COUNT_IF(
            QUANTITY <= 0
            OR UNIT_PRICE_CENTS < 0
            OR ORDER_STATUS NOT IN ('completed', 'refunded', 'cancelled')
        ),
        0,
        'Orders retain valid quantity, price, and status'
    FROM SECURE.FACT_TICKET_ORDER
    UNION ALL
    SELECT
        'orders_precede_events',
        COUNT_IF(TO_DATE(ORDERS.ORDERED_AT) > EVENT.EVENT_DATE),
        0,
        'Synthetic orders occur on or before their event date'
    FROM SECURE.FACT_TICKET_ORDER AS ORDERS
    JOIN SECURE.DIM_EVENT AS EVENT ON EVENT.EVENT_ID = ORDERS.EVENT_ID
    UNION ALL
    SELECT
        'engagements_within_campaign_window',
        COUNT_IF(
            ENGAGEMENT.OCCURRED_AT < CAMPAIGN.STARTS_AT
            OR ENGAGEMENT.OCCURRED_AT > CAMPAIGN.ENDS_AT
        ),
        0,
        'Synthetic engagement events stay inside campaign windows'
    FROM SECURE.FACT_ENGAGEMENT AS ENGAGEMENT
    JOIN SECURE.DIM_CAMPAIGN AS CAMPAIGN
        ON CAMPAIGN.CAMPAIGN_ID = ENGAGEMENT.CAMPAIGN_ID
    UNION ALL
    SELECT
        'event_capacity_guardrail',
        COUNT_IF(TICKETS_SOLD > CAPACITY OR CAPACITY_UTILIZATION > 1),
        0,
        'Completed ticket volume does not exceed event capacity'
    FROM ANALYTICS.MART_EVENT_PERFORMANCE
    UNION ALL
    SELECT
        'email_hash_shape',
        COUNT_IF(NOT REGEXP_LIKE(EMAIL_HASH, '^[0-9a-f]{64}$')),
        0,
        'Synthetic identity derivatives retain the declared hash shape'
    FROM SECURE.DIM_FAN
    UNION ALL
    SELECT
        'source_row_hash_shape',
        SUM(INVALID_ROWS),
        0,
        'Every current-state model retains a lowercase SHA-256 fingerprint'
    FROM (
        SELECT COUNT_IF(NOT REGEXP_LIKE(SOURCE_ROW_HASH, '^[0-9a-f]{64}$')) AS INVALID_ROWS
        FROM SECURE.DIM_EVENT
        UNION ALL
        SELECT COUNT_IF(NOT REGEXP_LIKE(SOURCE_ROW_HASH, '^[0-9a-f]{64}$'))
        FROM SECURE.DIM_FAN
        UNION ALL
        SELECT COUNT_IF(NOT REGEXP_LIKE(SOURCE_ROW_HASH, '^[0-9a-f]{64}$'))
        FROM SECURE.DIM_CAMPAIGN
        UNION ALL
        SELECT COUNT_IF(NOT REGEXP_LIKE(SOURCE_ROW_HASH, '^[0-9a-f]{64}$'))
        FROM SECURE.FACT_CONSENT_EVENT
        UNION ALL
        SELECT COUNT_IF(NOT REGEXP_LIKE(SOURCE_ROW_HASH, '^[0-9a-f]{64}$'))
        FROM SECURE.FACT_TICKET_ORDER
        UNION ALL
        SELECT COUNT_IF(NOT REGEXP_LIKE(SOURCE_ROW_HASH, '^[0-9a-f]{64}$'))
        FROM SECURE.FACT_ENGAGEMENT
    )
    UNION ALL
    SELECT
        'fan_mart_coverage',
        ABS(
            (SELECT COUNT(*) FROM SECURE.DIM_FAN)
            - (SELECT COUNT(*) FROM ANALYTICS.MART_FAN_PROFILE)
        ),
        0,
        'Fan mart contains one row per modeled fan'
    UNION ALL
    SELECT
        'event_mart_coverage',
        ABS(
            (SELECT COUNT(*) FROM SECURE.DIM_EVENT)
            - (SELECT COUNT(*) FROM ANALYTICS.MART_EVENT_PERFORMANCE)
        ),
        0,
        'Event mart contains one row per modeled event'
    UNION ALL
    SELECT
        'email_hash_excluded_from_analytics',
        COUNT_IF(COLUMN_NAME = 'EMAIL_HASH'),
        0,
        'Reporting views expose no synthetic email hash'
    FROM INFORMATION_SCHEMA.COLUMNS
    WHERE TABLE_SCHEMA = 'ANALYTICS'
)
SELECT
    CHECK_NAME,
    OBSERVED,
    EXPECTED,
    OBSERVED = EXPECTED AS PASSED,
    DETAIL
FROM CHECKS
ORDER BY CHECK_NAME;

-- Compact evidence summary.
SELECT
    CURRENT_REGION() AS REGION,
    (SELECT COUNT(*) FROM SECURE.DIM_EVENT) AS EVENTS,
    (SELECT COUNT(*) FROM SECURE.DIM_FAN) AS FANS,
    (SELECT COUNT(*) FROM SECURE.DIM_CAMPAIGN) AS CAMPAIGNS,
    (SELECT COUNT(*) FROM SECURE.FACT_CONSENT_EVENT) AS CONSENTS,
    (SELECT COUNT(*) FROM SECURE.FACT_TICKET_ORDER) AS ORDERS,
    (SELECT COUNT(*) FROM SECURE.FACT_ENGAGEMENT) AS ENGAGEMENTS,
    (SELECT COUNT(*) FROM AUDIT.ETL_REJECT) AS REJECTS,
    (SELECT COUNT(*) FROM ANALYTICS.QUALITY_RESULTS) AS QUALITY_CHECKS,
    (
        SELECT COUNT_IF(NOT PASSED)
        FROM ANALYTICS.QUALITY_RESULTS
    ) AS FAILED_CHECKS;

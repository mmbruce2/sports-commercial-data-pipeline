-- Small cloud smoke fixture for the verified Snowflake trial.
-- Synthetic portfolio data only. This is deliberately not an employer-scale load.

USE ROLE SYSADMIN;
USE WAREHOUSE SPORTS_PIPELINE_WH;
USE DATABASE SPORTS_COMMERCIAL_PORTFOLIO;

SET BATCH_ID = 'batch_snowflake_smoke_003';

-- Never replace source rows beneath retained successful audit evidence. Exact replay
-- runs 20_merge.sql again without re-running this seed.
EXECUTE IMMEDIATE $$
DECLARE
    BATCH_ALREADY_SUCCEEDED EXCEPTION (
        -20002,
        'BATCH_ALREADY_SUCCEEDED: retained successful raw rows are immutable'
    );
BEGIN
    IF (EXISTS(
        SELECT 1
        FROM SPORTS_COMMERCIAL_PORTFOLIO.AUDIT.ETL_BATCH
        WHERE BATCH_ID = $BATCH_ID
          AND STATUS = 'succeeded'
    )) THEN
        RAISE BATCH_ALREADY_SUCCEEDED;
    END IF;
    RETURN 'seed identity accepted';
END;
$$;

-- Keep replacement of the six-table fixture atomic. If a client interrupts this
-- script before COMMIT, issue ROLLBACK before re-running it in the same session.
BEGIN TRANSACTION;

DELETE FROM RAW.ENGAGEMENTS WHERE LOAD_BATCH_ID = $BATCH_ID;
DELETE FROM RAW.TICKET_ORDERS WHERE LOAD_BATCH_ID = $BATCH_ID;
DELETE FROM RAW.CONSENTS WHERE LOAD_BATCH_ID = $BATCH_ID;
DELETE FROM RAW.CAMPAIGNS WHERE LOAD_BATCH_ID = $BATCH_ID;
DELETE FROM RAW.FANS WHERE LOAD_BATCH_ID = $BATCH_ID;
DELETE FROM RAW.EVENTS WHERE LOAD_BATCH_ID = $BATCH_ID;

INSERT INTO RAW.EVENTS (
    RAW_ROW_ID, EVENT_ID, EVENT_NAME, EVENT_DATE, VENUE_NAME, MARKET, CAPACITY,
    SOURCE_UPDATED_AT, LOAD_BATCH_ID
) VALUES (
    'raw|' || $BATCH_ID || '|events|event_cloud_001',
    'event_cloud_001',
    'Indianapolis Portfolio Event',
    '2026-09-01',
    'Central Indiana Stadium',
    'Indianapolis',
    6600,
    '2026-08-01T12:00:00Z',
    $BATCH_ID
);

INSERT INTO RAW.FANS (
    RAW_ROW_ID, FAN_ID, FAN_TOKEN, EMAIL_HASH, HOME_MARKET, CREATED_AT,
    SOURCE_UPDATED_AT, LOAD_BATCH_ID
)
SELECT
    'raw|' || $BATCH_ID || '|fans|' || COLUMN1,
    COLUMN1,
    COLUMN2,
    SHA2(COLUMN3, 256),
    COLUMN4,
    TO_TIMESTAMP_TZ(COLUMN5),
    TO_TIMESTAMP_TZ(COLUMN6),
    $BATCH_ID
FROM VALUES
    (
        'fan_cloud_001',
        'token_cloud_001',
        'fan-cloud-001@example.invalid',
        'Indianapolis',
        '2026-07-01T12:00:00Z',
        '2026-08-01T12:00:00Z'
    ),
    (
        'fan_cloud_002',
        'token_cloud_002',
        'fan-cloud-002@example.invalid',
        'Central Indiana',
        '2026-07-02T12:00:00Z',
        '2026-08-01T12:00:00Z'
    );

INSERT INTO RAW.CAMPAIGNS (
    RAW_ROW_ID, CAMPAIGN_ID, CAMPAIGN_NAME, CHANNEL, STARTS_AT, ENDS_AT,
    SOURCE_UPDATED_AT, LOAD_BATCH_ID
) VALUES (
    'raw|' || $BATCH_ID || '|campaigns|campaign_cloud_001',
    'campaign_cloud_001',
    'Portfolio Home Event Campaign',
    'email',
    '2026-08-01T00:00:00Z',
    '2026-08-10T23:59:59Z',
    '2026-08-01T12:00:00Z',
    $BATCH_ID
);

INSERT INTO RAW.CONSENTS (
    RAW_ROW_ID, CONSENT_EVENT_ID, FAN_ID, CHANNEL, CONSENT_STATUS, EFFECTIVE_AT,
    SOURCE_UPDATED_AT, LOAD_BATCH_ID
) VALUES (
    'raw|' || $BATCH_ID || '|consents|consent_cloud_001',
    'consent_cloud_001',
    'fan_cloud_001',
    'email',
    'granted',
    '2026-08-01T12:00:00Z',
    '2026-08-01T12:00:00Z',
    $BATCH_ID
);

INSERT INTO RAW.TICKET_ORDERS (
    RAW_ROW_ID, ORDER_ID, FAN_ID, EVENT_ID, CAMPAIGN_ID, ORDERED_AT, QUANTITY,
    UNIT_PRICE_CENTS, ORDER_STATUS, SOURCE_UPDATED_AT, LOAD_BATCH_ID
)
SELECT
    'raw|' || $BATCH_ID || '|ticket_orders|' || COLUMN1,
    COLUMN1,
    COLUMN2,
    COLUMN3,
    COLUMN4,
    TO_TIMESTAMP_TZ(COLUMN5),
    COLUMN6,
    COLUMN7,
    COLUMN8,
    TO_TIMESTAMP_TZ(COLUMN9),
    $BATCH_ID
FROM VALUES
    (
        'order_cloud_001',
        'fan_cloud_001',
        'event_cloud_001',
        'campaign_cloud_001',
        '2026-08-05T12:00:00Z',
        2,
        7500,
        'completed',
        '2026-08-05T12:00:00Z'
    ),
    (
        'order_cloud_bad_quantity',
        'fan_cloud_001',
        'event_cloud_001',
        'campaign_cloud_001',
        '2026-08-05T12:01:00Z',
        0,
        7500,
        'completed',
        '2026-08-05T12:01:00Z'
    ),
    (
        'order_cloud_missing_fan',
        'fan_cloud_999',
        'event_cloud_001',
        'campaign_cloud_001',
        '2026-08-05T12:02:00Z',
        1,
        7500,
        'completed',
        '2026-08-05T12:02:00Z'
    );

INSERT INTO RAW.ENGAGEMENTS (
    RAW_ROW_ID, ENGAGEMENT_ID, FAN_ID, CAMPAIGN_ID, EVENT_TYPE, OCCURRED_AT,
    SOURCE_UPDATED_AT, LOAD_BATCH_ID
) VALUES (
    'raw|' || $BATCH_ID || '|engagements|engagement_cloud_001',
    'engagement_cloud_001',
    'fan_cloud_001',
    'campaign_cloud_001',
    'click',
    '2026-08-02T12:00:00Z',
    '2026-08-02T12:00:00Z',
    $BATCH_ID
);

COMMIT;

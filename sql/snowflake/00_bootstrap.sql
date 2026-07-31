-- Sports Commercial Data Pipeline
-- Snowflake bootstrap for the private synthetic portfolio environment.
-- Execute as SYSADMIN. No real fan, employer, NFL, or vendor data belongs here.

USE ROLE SYSADMIN;

CREATE WAREHOUSE IF NOT EXISTS SPORTS_PIPELINE_WH
    WAREHOUSE_SIZE = 'XSMALL'
    AUTO_SUSPEND = 60
    AUTO_RESUME = TRUE
    INITIALLY_SUSPENDED = TRUE
    COMMENT = 'X-small compute for a private synthetic sports data portfolio';

CREATE DATABASE IF NOT EXISTS SPORTS_COMMERCIAL_PORTFOLIO
    COMMENT = 'Private portfolio simulation using deterministic synthetic data only';

USE DATABASE SPORTS_COMMERCIAL_PORTFOLIO;

CREATE SCHEMA IF NOT EXISTS RAW
    COMMENT = 'Synthetic landing records and load metadata';
CREATE SCHEMA IF NOT EXISTS STG
    COMMENT = 'Typed and fingerprinted synthetic staging views';
CREATE SCHEMA IF NOT EXISTS SECURE
    COMMENT = 'Restricted current-state models and synthetic identity derivatives';
CREATE SCHEMA IF NOT EXISTS ANALYTICS
    COMMENT = 'Reporting-safe synthetic marts';
CREATE SCHEMA IF NOT EXISTS AUDIT
    COMMENT = 'Batch controls and rejected-row evidence';

CREATE FILE FORMAT IF NOT EXISTS RAW.CSV_V1
    TYPE = CSV
    PARSE_HEADER = TRUE
    FIELD_OPTIONALLY_ENCLOSED_BY = '"'
    TRIM_SPACE = TRUE
    ERROR_ON_COLUMN_COUNT_MISMATCH = TRUE
    COMMENT = 'Exact-header synthetic CSV contract';

CREATE STAGE IF NOT EXISTS RAW.SPORTS_CSV_STAGE
    FILE_FORMAT = RAW.CSV_V1
    COMMENT = 'Internal stage for generated synthetic fixtures only';

ALTER WAREHOUSE SPORTS_PIPELINE_WH SET
    WAREHOUSE_SIZE = 'XSMALL'
    AUTO_SUSPEND = 60
    AUTO_RESUME = TRUE;

USE WAREHOUSE SPORTS_PIPELINE_WH;
USE SCHEMA RAW;

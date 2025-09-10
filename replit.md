# Lab QA IQR Monitoring System

## Overview

This is a laboratory quality assurance monitoring system that uses Interquartile Range (IQR) methodology to detect anomalies in lab test results. The system ingests laboratory test data, harmonizes test codes across different labs, aggregates weekly metrics, computes expected ranges using statistical methods, and generates alerts for outliers. It features a web dashboard for visualizing trends, quality flags, and performance heatmaps.

## User Preferences

Preferred communication style: Simple, everyday language.

## System Architecture

### Data Processing Pipeline
The system follows an ETL (Extract, Transform, Load) architecture with the following stages:
1. **Data Ingestion**: Accepts CSV uploads and stores raw data in staging tables
2. **Harmonization**: Maps laboratory codes and test names to canonical formats using regex patterns
3. **Aggregation**: Computes weekly metrics (positivity rates, test counts) per lab-test combination
4. **Range Calculation**: Uses IQR methodology to compute expected ranges with configurable multipliers
5. **Outlier Detection**: Flags results outside expected ranges with severity levels (warning/critical)
6. **Alert Generation**: Sends notifications via Slack webhooks for critical flags

### Web Application Framework
- **Backend**: FastAPI with server-side rendering using Jinja2 templates
- **Frontend**: Bootstrap dark theme with HTMX for dynamic updates and Chart.js for visualizations
- **Routing**: RESTful API endpoints plus server-rendered pages for dashboard, trends, flags, and heatmaps

### Data Storage Strategy
- **Primary Database**: DuckDB single-file database for OLAP workloads
- **Schema Design**: Star schema with staging tables, fact tables for metrics, and reference tables for mappings
- **Data Model**: Weekly grain for aggregated metrics, supporting multiple labs and test types

### Authentication & Security
- **Admin Authentication**: Simple shared key authentication via environment variable
- **API Security**: Admin key required for data modification endpoints
- **Data Protection**: No PHI in POC version, designed for synthetic demo data

### Scheduling & Automation
- **Job Scheduler**: APScheduler for in-process task scheduling
- **ETL Automation**: Configurable cron triggers for automated pipeline execution
- **Job Tracking**: ETL execution logs with status tracking and error handling

### Configuration Management
- **Settings**: YAML-based configuration for IQR parameters, thresholds, and demo data generation
- **Environment Variables**: Sensitive data like admin keys and webhook URLs stored in environment
- **Demo Data**: Built-in synthetic data generator for testing and demonstrations

## External Dependencies

### Core Libraries
- **FastAPI**: Web framework for REST API and server-side rendering
- **DuckDB**: Embedded analytical database for data processing
- **Pandas**: Data manipulation and analysis operations
- **APScheduler**: Background job scheduling for automated ETL runs

### Frontend Technologies
- **Bootstrap**: UI framework with dark theme styling
- **HTMX**: Dynamic HTML updates without full page reloads
- **Chart.js**: Charting library for trends, heatmaps, and statistical visualizations
- **Jinja2**: Server-side template engine for HTML generation

### Alert Integrations
- **Slack Webhooks**: Primary alert delivery mechanism for critical quality flags
- **SMTP** (optional): Email notifications for quality alerts

### Development & Testing
- **Pytest**: Unit testing framework for ETL processes and API endpoints
- **Uvicorn**: ASGI server for FastAPI application hosting

### Future Extensibility
- **Database Migration Path**: Designed to easily swap DuckDB for Snowflake or other data warehouses
- **Spark Integration**: Architecture supports adding PySpark for larger-scale data processing
- **Multi-tenant Support**: Schema designed to support multiple laboratory organizations
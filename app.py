import os
import logging
from datetime import datetime, timedelta
from typing import List, Optional
import io
import pandas as pd

from fastapi import FastAPI, Request, Form, File, UploadFile, HTTPException, Depends, Header
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
import yaml

from database import DatabaseManager
from etl import ETLProcessor
from alerts import AlertManager
from seed_demo import DemoDataGenerator

# Configure logging
logging.basicConfig(level=logging.DEBUG)
logger = logging.getLogger(__name__)

# Initialize FastAPI app
app = FastAPI(title="Lab QA IQR Monitoring", version="1.0.0")

# Mount static files
app.mount("/static", StaticFiles(directory="static"), name="static")

# Templates
templates = Jinja2Templates(directory="templates")

# Load configuration
with open("config.yaml", "r") as f:
    config = yaml.safe_load(f)

# Initialize components
db_manager = DatabaseManager()
etl_processor = ETLProcessor(db_manager, config)
alert_manager = AlertManager(config)
demo_generator = DemoDataGenerator(db_manager, config)

# Admin key authentication
def verify_admin_key(x_admin_key: Optional[str] = Header(None)):
    admin_key = os.getenv("ADMIN_KEY", config.get("admin_key", "admin123"))
    if x_admin_key != admin_key:
        raise HTTPException(status_code=401, detail="Invalid admin key")
    return True

# Initialize scheduler
scheduler = BackgroundScheduler()
scheduler.add_job(
    func=etl_processor.run_full_pipeline,
    trigger=CronTrigger(hour=2, minute=0),  # 02:00 UTC daily
    id="nightly_etl",
    name="Nightly ETL Pipeline",
    replace_existing=True
)
scheduler.start()

@app.on_event("startup")
async def startup_event():
    """Initialize database on startup"""
    await db_manager.init_database()
    logger.info("Application started successfully")

@app.on_event("shutdown")
async def shutdown_event():
    """Cleanup on shutdown"""
    scheduler.shutdown()
    await db_manager.close()
    logger.info("Application shutdown")

# Web Routes
@app.get("/", response_class=HTMLResponse)
async def home(request: Request):
    """Home dashboard with summary KPIs"""
    try:
        # Get summary statistics
        total_labs = await db_manager.get_total_labs()
        total_tests = await db_manager.get_total_tests()
        current_week_flags = await db_manager.get_current_week_flags()
        
        context = {
            "request": request,
            "total_labs": total_labs,
            "total_tests": total_tests,
            "flags_this_week": len(current_week_flags),
            "pct_out_of_range": 0 if total_labs == 0 else len(current_week_flags) / (total_labs * total_tests) * 100
        }
        return templates.TemplateResponse("home.html", context)
    except Exception as e:
        logger.error(f"Error in home route: {e}")
        context = {
            "request": request,
            "total_labs": 0,
            "total_tests": 0,
            "flags_this_week": 0,
            "pct_out_of_range": 0,
            "error": str(e)
        }
        return templates.TemplateResponse("home.html", context)

@app.get("/trend", response_class=HTMLResponse)
async def trend_page(request: Request, lab: Optional[str] = None, test: Optional[str] = None):
    """Trend chart page"""
    try:
        labs = await db_manager.get_all_labs()
        tests = await db_manager.get_all_tests()
        
        chart_data = None
        if lab and test:
            chart_data = await db_manager.get_trend_data(lab, test)
        
        context = {
            "request": request,
            "labs": labs,
            "tests": tests,
            "selected_lab": lab,
            "selected_test": test,
            "chart_data": chart_data
        }
        return templates.TemplateResponse("trend.html", context)
    except Exception as e:
        logger.error(f"Error in trend route: {e}")
        context = {
            "request": request,
            "labs": [],
            "tests": [],
            "error": str(e)
        }
        return templates.TemplateResponse("trend.html", context)

@app.get("/heatmap", response_class=HTMLResponse)
async def heatmap_page(request: Request, test: Optional[str] = None, month: Optional[str] = None):
    """Heatmap visualization page"""
    try:
        tests = await db_manager.get_all_tests()
        
        heatmap_data = None
        if test:
            heatmap_data = await db_manager.get_heatmap_data(test, month)
        
        context = {
            "request": request,
            "tests": tests,
            "selected_test": test,
            "selected_month": month,
            "heatmap_data": heatmap_data
        }
        return templates.TemplateResponse("heatmap.html", context)
    except Exception as e:
        logger.error(f"Error in heatmap route: {e}")
        context = {
            "request": request,
            "tests": [],
            "error": str(e)
        }
        return templates.TemplateResponse("heatmap.html", context)

@app.get("/flags", response_class=HTMLResponse)
async def flags_page(request: Request):
    """Flags table page"""
    try:
        flags = await db_manager.get_all_flags()
        labs = await db_manager.get_all_labs()
        tests = await db_manager.get_all_tests()
        
        context = {
            "request": request,
            "flags": flags,
            "labs": labs,
            "tests": tests
        }
        return templates.TemplateResponse("flags.html", context)
    except Exception as e:
        logger.error(f"Error in flags route: {e}")
        context = {
            "request": request,
            "flags": [],
            "labs": [],
            "tests": [],
            "error": str(e)
        }
        return templates.TemplateResponse("flags.html", context)

@app.get("/admin", response_class=HTMLResponse)
async def admin_page(request: Request):
    """Admin interface"""
    try:
        etl_logs = await db_manager.get_etl_logs()
        labs_count = await db_manager.get_staging_count()
        
        context = {
            "request": request,
            "etl_logs": etl_logs[:10],  # Last 10 runs
            "staging_count": labs_count
        }
        return templates.TemplateResponse("admin.html", context)
    except Exception as e:
        logger.error(f"Error in admin route: {e}")
        context = {
            "request": request,
            "etl_logs": [],
            "staging_count": 0,
            "error": str(e)
        }
        return templates.TemplateResponse("admin.html", context)

# API Routes
@app.post("/api/upload")
async def upload_csv(file: UploadFile = File(...), admin_auth: bool = Depends(verify_admin_key)):
    """Upload CSV file to staging"""
    try:
        if not file.filename or not file.filename.endswith('.csv'):
            raise HTTPException(status_code=400, detail="File must be a CSV")
        
        contents = await file.read()
        df = pd.read_csv(io.StringIO(contents.decode('utf-8')))
        
        # Validate required columns
        required_cols = ['lab_system_acn', 'lab_name_raw', 'order_code', 'result_name', 
                        'result_value', 'result_flag', 'result_date']
        missing_cols = [col for col in required_cols if col not in df.columns]
        if missing_cols:
            raise HTTPException(status_code=400, detail=f"Missing columns: {missing_cols}")
        
        rows_inserted = await db_manager.insert_staging_data(df)
        
        return {
            "status": "success",
            "message": f"Uploaded {rows_inserted} rows",
            "filename": file.filename
        }
    except Exception as e:
        logger.error(f"Error uploading CSV: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/generate-demo")
async def generate_demo_data(admin_auth: bool = Depends(verify_admin_key)):
    """Generate synthetic demo data"""
    try:
        rows_generated = await demo_generator.generate_demo_data()
        return {
            "status": "success",
            "message": f"Generated {rows_generated} demo records"
        }
    except Exception as e:
        logger.error(f"Error generating demo data: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/run-etl")
async def run_etl(admin_auth: bool = Depends(verify_admin_key)):
    """Run ETL pipeline manually"""
    try:
        result = await etl_processor.run_full_pipeline()
        return {
            "status": "success",
            "message": "ETL pipeline completed",
            "details": result
        }
    except Exception as e:
        logger.error(f"Error running ETL: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/metrics/weekly")
async def get_weekly_metrics(lab: Optional[str] = None, test: Optional[str] = None, 
                           start_date: Optional[str] = None, end_date: Optional[str] = None):
    """Get weekly metrics with optional filters"""
    try:
        metrics = await db_manager.get_weekly_metrics(lab, test, start_date, end_date)
        return metrics
    except Exception as e:
        logger.error(f"Error getting weekly metrics: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/flags")
async def get_flags(lab: Optional[str] = None, test: Optional[str] = None, 
                   severity: Optional[str] = None):
    """Get flags with optional filters"""
    try:
        flags = await db_manager.get_flags(lab, test, severity)
        return flags
    except Exception as e:
        logger.error(f"Error getting flags: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/bands")
async def get_bands(lab: Optional[str] = None, test: Optional[str] = None):
    """Get expected ranges/bands with optional filters"""
    try:
        bands = await db_manager.get_expected_ranges(lab, test)
        return bands
    except Exception as e:
        logger.error(f"Error getting bands: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/flags/export")
async def export_flags_csv():
    """Export flags as CSV"""
    try:
        flags = await db_manager.get_all_flags()
        
        # Convert to DataFrame and CSV
        df = pd.DataFrame(flags)
        output = io.StringIO()
        df.to_csv(output, index=False)
        output.seek(0)
        
        response = StreamingResponse(
            io.BytesIO(output.getvalue().encode()),
            media_type="text/csv",
            headers={"Content-Disposition": "attachment; filename=flags_export.csv"}
        )
        return response
    except Exception as e:
        logger.error(f"Error exporting flags: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/healthz")
async def health_check():
    """Health check endpoint"""
    try:
        # Test database connection
        await db_manager.test_connection()
        return {
            "status": "healthy",
            "timestamp": datetime.utcnow().isoformat(),
            "database": "connected"
        }
    except Exception as e:
        logger.error(f"Health check failed: {e}")
        raise HTTPException(status_code=503, detail=f"Service unhealthy: {str(e)}")

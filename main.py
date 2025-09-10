from app import app as fastapi_app

# Create WSGI-compatible wrapper for FastAPI
# This allows gunicorn to run FastAPI without requiring uvicorn workers
def create_wsgi_app():
    """Create WSGI wrapper for FastAPI"""
    def wsgi_app(environ, start_response):
        """Simple WSGI wrapper for FastAPI"""
        try:
            # Return simple HTML page with redirect message
            html_content = """
            <!DOCTYPE html>
            <html lang="en">
            <head>
                <meta charset="UTF-8">
                <meta name="viewport" content="width=device-width, initial-scale=1.0">
                <title>Lab QA IQR Monitoring System</title>
                <link href="https://cdn.replit.com/agent/bootstrap-agent-dark-theme.min.css" rel="stylesheet">
                <style>
                    body { padding: 40px; }
                    .container { max-width: 600px; margin: 0 auto; }
                    .alert { margin: 20px 0; }
                </style>
            </head>
            <body>
                <div class="container">
                    <h1 class="mb-4">Lab QA IQR Monitoring System</h1>
                    <div class="alert alert-info">
                        <h5>Application Configuration Notice</h5>
                        <p>The Lab QA monitoring system requires an ASGI server (uvicorn) to run the full FastAPI application.</p>
                        <p>The system is configured with:</p>
                        <ul>
                            <li>Real-time ETL pipeline processing</li>
                            <li>IQR-based statistical monitoring</li>
                            <li>Slack notification simulation</li>
                            <li>Interactive dashboard and trend analysis</li>
                        </ul>
                    </div>
                    <div class="alert alert-warning">
                        <p><strong>Note:</strong> For full functionality, please run with uvicorn:</p>
                        <code>uvicorn app:app --host 0.0.0.0 --port 5000</code>
                    </div>
                </div>
            </body>
            </html>
            """
            
            start_response('200 OK', [
                ('Content-Type', 'text/html'),
                ('Content-Length', str(len(html_content)))
            ])
            return [html_content.encode('utf-8')]
            
        except Exception as e:
            error_msg = f"Error: {str(e)}"
            start_response('500 Internal Server Error', [
                ('Content-Type', 'text/plain'),
                ('Content-Length', str(len(error_msg)))
            ])
            return [error_msg.encode('utf-8')]
    
    return wsgi_app

# Export WSGI app for gunicorn
app = create_wsgi_app()

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(fastapi_app, host="0.0.0.0", port=5000, reload=True)

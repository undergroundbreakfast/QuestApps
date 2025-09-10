// Lab QA Monitoring - Main Application JavaScript

class LabQAApp {
    constructor() {
        this.init();
    }

    init() {
        this.setupEventListeners();
        this.setupHTMX();
        this.checkAlerts();
        this.updateLastETL();
    }

    setupEventListeners() {
        // Global error handler
        window.addEventListener('error', (e) => {
            console.error('Application error:', e.error);
        });

        // Page visibility change handler
        document.addEventListener('visibilitychange', () => {
            if (!document.hidden) {
                this.refreshCurrentPage();
            }
        });

        // Keyboard shortcuts
        document.addEventListener('keydown', (e) => {
            if (e.ctrlKey || e.metaKey) {
                switch (e.key) {
                    case 'r':
                        e.preventDefault();
                        this.refreshCurrentPage();
                        break;
                    case '/':
                        e.preventDefault();
                        this.focusSearch();
                        break;
                }
            }
        });
    }

    setupHTMX() {
        // HTMX error handling
        document.addEventListener('htmx:responseError', (e) => {
            console.error('HTMX error:', e.detail);
            this.showAlert('Request failed. Please try again.', 'danger');
        });

        // HTMX loading indicators
        document.addEventListener('htmx:beforeRequest', (e) => {
            this.showLoading(true);
        });

        document.addEventListener('htmx:afterRequest', (e) => {
            this.showLoading(false);
        });

        // HTMX success handling
        document.addEventListener('htmx:afterSwap', (e) => {
            // Re-initialize any components that might have been replaced
            this.initializeComponents();
        });
    }

    showLoading(show) {
        const indicators = document.querySelectorAll('.loading-indicator');
        indicators.forEach(indicator => {
            indicator.style.display = show ? 'block' : 'none';
        });
    }

    initializeComponents() {
        // Re-initialize tooltips
        const tooltipTriggerList = [].slice.call(document.querySelectorAll('[data-bs-toggle="tooltip"]'));
        tooltipTriggerList.map(tooltipTriggerEl => new bootstrap.Tooltip(tooltipTriggerEl));

        // Re-initialize popovers
        const popoverTriggerList = [].slice.call(document.querySelectorAll('[data-bs-toggle="popover"]'));
        popoverTriggerList.map(popoverTriggerEl => new bootstrap.Popover(popoverTriggerEl));
    }

    refreshCurrentPage() {
        // Intelligent refresh based on current page
        const path = window.location.pathname;
        
        if (path === '/') {
            this.refreshDashboard();
        } else if (path === '/flags') {
            this.refreshFlags();
        } else if (path === '/admin') {
            this.refreshAdmin();
        } else {
            window.location.reload();
        }
    }

    refreshDashboard() {
        // Refresh KPI cards
        fetch('/api/dashboard/kpis')
            .then(response => response.json())
            .then(data => {
                this.updateKPIs(data);
            })
            .catch(error => {
                console.error('Error refreshing dashboard:', error);
            });
    }

    refreshFlags() {
        // Trigger HTMX refresh for flags table
        const flagsTable = document.getElementById('flagsTable');
        if (flagsTable) {
            htmx.trigger(flagsTable, 'refresh');
        }
    }

    refreshAdmin() {
        window.location.reload();
    }

    updateKPIs(data) {
        // Update KPI values if elements exist
        const kpiElements = {
            'total_labs': data.total_labs,
            'total_tests': data.total_tests,
            'flags_this_week': data.flags_this_week,
            'pct_out_of_range': data.pct_out_of_range
        };

        Object.entries(kpiElements).forEach(([id, value]) => {
            const element = document.getElementById(id);
            if (element) {
                element.textContent = typeof value === 'number' && id === 'pct_out_of_range' 
                    ? value.toFixed(1) + '%' 
                    : value;
            }
        });
    }

    checkAlerts() {
        // Check for critical alerts
        fetch('/api/flags?severity=critical&limit=1')
            .then(response => response.json())
            .then(data => {
                if (data.length > 0) {
                    this.showCriticalAlert(data[0]);
                }
            })
            .catch(error => {
                console.error('Error checking alerts:', error);
            });
    }

    showCriticalAlert(flag) {
        const alertBanner = document.getElementById('alert-banner');
        const alertMessage = document.getElementById('alert-message');
        
        if (alertBanner && alertMessage) {
            alertMessage.textContent = `Critical flag detected for ${flag.lab_id} - ${flag.canonical_test}`;
            alertBanner.style.display = 'block';
            
            // Auto-hide after 10 seconds
            setTimeout(() => {
                alertBanner.style.display = 'none';
            }, 10000);
        }
    }

    updateLastETL() {
        // Update last ETL time in navbar
        fetch('/api/etl/last-run')
            .then(response => response.json())
            .then(data => {
                const lastETLElement = document.getElementById('last-etl');
                if (lastETLElement && data.last_run) {
                    const date = new Date(data.last_run);
                    lastETLElement.textContent = date.toLocaleString();
                }
            })
            .catch(error => {
                console.error('Error fetching last ETL time:', error);
            });
    }

    focusSearch() {
        const searchInputs = document.querySelectorAll('input[type="search"], .search-input');
        if (searchInputs.length > 0) {
            searchInputs[0].focus();
        }
    }

    showAlert(message, type = 'info', duration = 5000) {
        const alertId = 'alert-' + Date.now();
        const alertHtml = `
            <div id="${alertId}" class="alert alert-${type} alert-dismissible fade show" role="alert">
                ${message}
                <button type="button" class="btn-close" data-bs-dismiss="alert"></button>
            </div>
        `;
        
        const container = document.querySelector('.container');
        if (container) {
            container.insertAdjacentHTML('afterbegin', alertHtml);
            
            // Auto-dismiss
            if (duration > 0) {
                setTimeout(() => {
                    const alert = document.getElementById(alertId);
                    if (alert) {
                        const bsAlert = new bootstrap.Alert(alert);
                        bsAlert.close();
                    }
                }, duration);
            }
        }
    }

    // Utility methods
    formatPercentage(value, decimals = 1) {
        return (value * 100).toFixed(decimals) + '%';
    }

    formatDate(dateString) {
        const date = new Date(dateString);
        return date.toLocaleDateString();
    }

    formatDateTime(dateString) {
        const date = new Date(dateString);
        return date.toLocaleString();
    }

    formatNumber(value, decimals = 0) {
        return Number(value).toFixed(decimals);
    }

    // API helper methods
    async apiCall(url, options = {}) {
        const defaultOptions = {
            headers: {
                'Content-Type': 'application/json',
            }
        };

        const mergedOptions = { ...defaultOptions, ...options };
        
        try {
            const response = await fetch(url, mergedOptions);
            
            if (!response.ok) {
                throw new Error(`HTTP error! status: ${response.status}`);
            }
            
            const data = await response.json();
            return data;
        } catch (error) {
            console.error('API call failed:', error);
            this.showAlert('Request failed: ' + error.message, 'danger');
            throw error;
        }
    }

    async apiCallWithAuth(url, options = {}) {
        const adminKey = localStorage.getItem('adminKey') || 'admin123';
        
        const authOptions = {
            ...options,
            headers: {
                ...options.headers,
                'X-Admin-Key': adminKey
            }
        };
        
        return this.apiCall(url, authOptions);
    }
}

// Utility functions (global scope)
function exportTableToCSV(tableId, filename = 'export.csv') {
    const table = document.getElementById(tableId);
    if (!table) return;

    const rows = table.querySelectorAll('tr');
    const csv = [];

    rows.forEach(row => {
        const cols = row.querySelectorAll('td, th');
        const rowData = [];
        
        cols.forEach(col => {
            // Clean the text content
            let text = col.textContent.trim();
            // Escape quotes and wrap in quotes if contains comma
            if (text.includes(',') || text.includes('"')) {
                text = '"' + text.replace(/"/g, '""') + '"';
            }
            rowData.push(text);
        });
        
        csv.push(rowData.join(','));
    });

    // Create download link
    const csvContent = csv.join('\n');
    const blob = new Blob([csvContent], { type: 'text/csv;charset=utf-8;' });
    const link = document.createElement('a');
    
    if (link.download !== undefined) {
        const url = URL.createObjectURL(blob);
        link.setAttribute('href', url);
        link.setAttribute('download', filename);
        link.style.visibility = 'hidden';
        document.body.appendChild(link);
        link.click();
        document.body.removeChild(link);
    }
}

function copyToClipboard(text) {
    if (navigator.clipboard) {
        navigator.clipboard.writeText(text).then(() => {
            app.showAlert('Copied to clipboard', 'success', 2000);
        });
    } else {
        // Fallback for older browsers
        const textArea = document.createElement('textarea');
        textArea.value = text;
        document.body.appendChild(textArea);
        textArea.focus();
        textArea.select();
        
        try {
            document.execCommand('copy');
            app.showAlert('Copied to clipboard', 'success', 2000);
        } catch (err) {
            app.showAlert('Failed to copy to clipboard', 'danger');
        }
        
        document.body.removeChild(textArea);
    }
}

function downloadJSON(data, filename = 'data.json') {
    const jsonStr = JSON.stringify(data, null, 2);
    const blob = new Blob([jsonStr], { type: 'application/json' });
    const link = document.createElement('a');
    
    link.href = URL.createObjectURL(blob);
    link.download = filename;
    link.click();
    
    URL.revokeObjectURL(link.href);
}

// Initialize application when DOM is ready
let app;
document.addEventListener('DOMContentLoaded', function() {
    app = new LabQAApp();
    
    // Initialize Bootstrap components
    app.initializeComponents();
    
    // Set up periodic refresh for dashboard
    if (window.location.pathname === '/') {
        setInterval(() => {
            if (!document.hidden) {
                app.checkAlerts();
            }
        }, 60000); // Check every minute
    }
});

// Global error handler
window.addEventListener('unhandledrejection', function(e) {
    console.error('Unhandled promise rejection:', e.reason);
    if (app) {
        app.showAlert('An unexpected error occurred', 'danger');
    }
});

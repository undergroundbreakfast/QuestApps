// Lab QA Monitoring - Chart Utilities and Configurations

class ChartManager {
    constructor() {
        this.charts = new Map();
        this.defaultColors = {
            primary: '#3B82F6',
            secondary: '#10B981',
            warning: '#F59E0B',
            danger: '#EF4444',
            info: '#06B6D4',
            success: '#10B981',
            light: '#F8F9FA',
            dark: '#212529'
        };
        
        // Set Chart.js defaults for dark theme
        this.setChartDefaults();
    }

    setChartDefaults() {
        Chart.defaults.color = '#E5E7EB';
        Chart.defaults.borderColor = '#374151';
        Chart.defaults.backgroundColor = 'rgba(59, 130, 246, 0.1)';
        
        Chart.defaults.plugins.legend.labels.usePointStyle = true;
        Chart.defaults.plugins.legend.labels.boxHeight = 8;
        
        Chart.defaults.scales.linear.grid.color = 'rgba(55, 65, 81, 0.3)';
        Chart.defaults.scales.linear.ticks.color = '#9CA3AF';
        
        Chart.defaults.scales.category.grid.color = 'rgba(55, 65, 81, 0.3)';
        Chart.defaults.scales.category.ticks.color = '#9CA3AF';
    }

    createTrendChart(canvasId, data) {
        const ctx = document.getElementById(canvasId);
        if (!ctx) return null;

        const chart = new Chart(ctx, {
            type: 'line',
            data: {
                labels: data.dates,
                datasets: [
                    {
                        label: 'Expected Range (Lower)',
                        data: data.lower_bounds,
                        borderColor: 'rgba(16, 185, 129, 0.6)',
                        backgroundColor: 'rgba(16, 185, 129, 0.1)',
                        fill: '+1',
                        pointRadius: 0,
                        pointHoverRadius: 0,
                        borderWidth: 1,
                        order: 3
                    },
                    {
                        label: 'Expected Range (Upper)',
                        data: data.upper_bounds,
                        borderColor: 'rgba(16, 185, 129, 0.6)',
                        backgroundColor: 'rgba(16, 185, 129, 0.1)',
                        fill: false,
                        pointRadius: 0,
                        pointHoverRadius: 0,
                        borderWidth: 1,
                        order: 2
                    },
                    {
                        label: 'Positivity Rate',
                        data: data.values,
                        borderColor: this.defaultColors.primary,
                        backgroundColor: this.defaultColors.primary,
                        pointBackgroundColor: data.dates.map(date => {
                            const flag = data.flags[date];
                            if (flag === 'critical') return this.defaultColors.danger;
                            if (flag === 'warn') return this.defaultColors.warning;
                            return this.defaultColors.primary;
                        }),
                        pointBorderColor: data.dates.map(date => {
                            const flag = data.flags[date];
                            if (flag === 'critical') return this.defaultColors.danger;
                            if (flag === 'warn') return this.defaultColors.warning;
                            return this.defaultColors.primary;
                        }),
                        pointRadius: 4,
                        pointHoverRadius: 6,
                        borderWidth: 2,
                        fill: false,
                        order: 1
                    }
                ]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                interaction: {
                    mode: 'index',
                    intersect: false,
                },
                plugins: {
                    title: {
                        display: false
                    },
                    legend: {
                        display: true,
                        position: 'bottom',
                        labels: {
                            filter: (legendItem, chartData) => {
                                // Hide the lower bound from legend (it's just for fill)
                                return legendItem.text !== 'Expected Range (Lower)';
                            }
                        }
                    },
                    tooltip: {
                        backgroundColor: 'rgba(0, 0, 0, 0.8)',
                        titleColor: '#F9FAFB',
                        bodyColor: '#F9FAFB',
                        borderColor: '#374151',
                        borderWidth: 1,
                        callbacks: {
                            title: (context) => {
                                return 'Week: ' + context[0].label;
                            },
                            afterBody: (context) => {
                                const index = context[0].dataIndex;
                                const count = data.counts[index];
                                const flag = data.flags[data.dates[index]];
                                
                                let result = [`Total Tests: ${count || 'N/A'}`];
                                if (flag) {
                                    result.push(`Status: ${flag.toUpperCase()}`);
                                }
                                return result;
                            }
                        }
                    }
                },
                scales: {
                    x: {
                        display: true,
                        title: {
                            display: true,
                            text: 'Week',
                            color: '#9CA3AF'
                        },
                        ticks: {
                            maxTicksLimit: 10,
                            callback: function(value, index) {
                                // Show every nth label to avoid crowding
                                return index % Math.ceil(this.chart.data.labels.length / 8) === 0 
                                    ? this.chart.data.labels[index] 
                                    : '';
                            }
                        }
                    },
                    y: {
                        display: true,
                        title: {
                            display: true,
                            text: 'Positivity Rate',
                            color: '#9CA3AF'
                        },
                        min: 0,
                        max: Math.max(1, Math.max(...data.values.filter(v => v !== null)) * 1.1),
                        ticks: {
                            callback: function(value) {
                                return (value * 100).toFixed(1) + '%';
                            }
                        }
                    }
                }
            }
        });

        this.charts.set(canvasId, chart);
        return chart;
    }

    createHeatmap(canvasId, data) {
        const ctx = document.getElementById(canvasId);
        if (!ctx) return null;

        const chart = new Chart(ctx, {
            type: 'matrix',
            data: {
                datasets: [{
                    label: 'Positivity Rate',
                    data: data.data,
                    backgroundColor: (context) => {
                        if (!context.parsed) return 'rgba(0,0,0,0)';
                        const value = context.parsed.v;
                        return this.getHeatmapColor(value);
                    },
                    borderColor: (context) => {
                        if (!context.parsed) return 'transparent';
                        return context.parsed.flagged ? this.defaultColors.danger : 'rgba(55, 65, 81, 0.3)';
                    },
                    borderWidth: (context) => {
                        if (!context.parsed) return 0;
                        return context.parsed.flagged ? 3 : 1;
                    },
                    width: ({chart}) => (chart.chartArea || {}).width / data.weeks.length,
                    height: ({chart}) => (chart.chartArea || {}).height / data.labs.length,
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: {
                    legend: {
                        display: false
                    },
                    tooltip: {
                        backgroundColor: 'rgba(0, 0, 0, 0.8)',
                        titleColor: '#F9FAFB',
                        bodyColor: '#F9FAFB',
                        borderColor: '#374151',
                        borderWidth: 1,
                        callbacks: {
                            title: (context) => {
                                const point = context[0];
                                const weekIndex = point.parsed.x;
                                const labIndex = point.parsed.y;
                                return `${data.labs[labIndex]} - Week ${data.weeks[weekIndex]}`;
                            },
                            label: (context) => {
                                const value = context.parsed.v;
                                const flagged = context.parsed.flagged;
                                let label = `Positivity Rate: ${(value * 100).toFixed(1)}%`;
                                if (flagged) {
                                    label += ' (FLAGGED)';
                                }
                                return label;
                            }
                        }
                    }
                },
                scales: {
                    x: {
                        type: 'linear',
                        position: 'bottom',
                        min: 0,
                        max: data.weeks.length - 1,
                        ticks: {
                            stepSize: 1,
                            callback: (value) => {
                                const index = Math.floor(value);
                                return index < data.weeks.length ? data.weeks[index] : '';
                            },
                            maxTicksLimit: 10
                        },
                        title: {
                            display: true,
                            text: 'Week',
                            color: '#9CA3AF'
                        }
                    },
                    y: {
                        type: 'linear',
                        min: 0,
                        max: data.labs.length - 1,
                        ticks: {
                            stepSize: 1,
                            callback: (value) => {
                                const index = Math.floor(value);
                                return index < data.labs.length ? data.labs[index] : '';
                            }
                        },
                        title: {
                            display: true,
                            text: 'Laboratory',
                            color: '#9CA3AF'
                        }
                    }
                }
            }
        });

        this.charts.set(canvasId, chart);
        return chart;
    }

    createBarChart(canvasId, data, options = {}) {
        const ctx = document.getElementById(canvasId);
        if (!ctx) return null;

        const chart = new Chart(ctx, {
            type: 'bar',
            data: {
                labels: data.labels,
                datasets: [{
                    label: options.label || 'Value',
                    data: data.values,
                    backgroundColor: options.backgroundColor || this.defaultColors.primary,
                    borderColor: options.borderColor || this.defaultColors.primary,
                    borderWidth: 1
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: {
                    legend: {
                        display: options.showLegend !== false
                    },
                    tooltip: {
                        backgroundColor: 'rgba(0, 0, 0, 0.8)',
                        titleColor: '#F9FAFB',
                        bodyColor: '#F9FAFB',
                        borderColor: '#374151',
                        borderWidth: 1
                    }
                },
                scales: {
                    y: {
                        beginAtZero: true,
                        title: {
                            display: !!options.yAxisTitle,
                            text: options.yAxisTitle,
                            color: '#9CA3AF'
                        }
                    },
                    x: {
                        title: {
                            display: !!options.xAxisTitle,
                            text: options.xAxisTitle,
                            color: '#9CA3AF'
                        }
                    }
                }
            }
        });

        this.charts.set(canvasId, chart);
        return chart;
    }

    createPieChart(canvasId, data, options = {}) {
        const ctx = document.getElementById(canvasId);
        if (!ctx) return null;

        const chart = new Chart(ctx, {
            type: 'doughnut',
            data: {
                labels: data.labels,
                datasets: [{
                    data: data.values,
                    backgroundColor: options.colors || [
                        this.defaultColors.primary,
                        this.defaultColors.secondary,
                        this.defaultColors.warning,
                        this.defaultColors.danger,
                        this.defaultColors.info
                    ],
                    borderWidth: 2,
                    borderColor: '#1F2937'
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: {
                    legend: {
                        position: 'bottom'
                    },
                    tooltip: {
                        backgroundColor: 'rgba(0, 0, 0, 0.8)',
                        titleColor: '#F9FAFB',
                        bodyColor: '#F9FAFB',
                        borderColor: '#374151',
                        borderWidth: 1,
                        callbacks: {
                            label: (context) => {
                                const label = context.label || '';
                                const value = context.parsed;
                                const total = context.dataset.data.reduce((a, b) => a + b, 0);
                                const percentage = ((value / total) * 100).toFixed(1);
                                return `${label}: ${value} (${percentage}%)`;
                            }
                        }
                    }
                }
            }
        });

        this.charts.set(canvasId, chart);
        return chart;
    }

    getHeatmapColor(value) {
        // Create a color scale from blue (low) to red (high)
        const intensity = Math.min(value * 3, 1); // Scale for better visibility
        const r = Math.floor(intensity * 255);
        const g = Math.floor((1 - intensity) * 100);
        const b = Math.floor((1 - intensity) * 255);
        return `rgba(${r}, ${g}, ${b}, 0.8)`;
    }

    updateChart(canvasId, newData) {
        const chart = this.charts.get(canvasId);
        if (!chart) return;

        chart.data = newData;
        chart.update('active');
    }

    destroyChart(canvasId) {
        const chart = this.charts.get(canvasId);
        if (chart) {
            chart.destroy();
            this.charts.delete(canvasId);
        }
    }

    exportChart(canvasId, filename) {
        const chart = this.charts.get(canvasId);
        if (!chart) return;

        const link = document.createElement('a');
        link.download = filename || `chart-${Date.now()}.png`;
        link.href = chart.toBase64Image('image/png', 1.0);
        link.click();
    }

    resizeCharts() {
        this.charts.forEach(chart => {
            chart.resize();
        });
    }

    // Utility method to format data for charts
    static formatTrendData(rawData) {
        return {
            dates: rawData.map(d => d.week_start),
            values: rawData.map(d => d.positivity_rate),
            counts: rawData.map(d => d.total_count),
            lower_bounds: rawData.map(d => d.exp_range_l || 0),
            upper_bounds: rawData.map(d => d.exp_range_h || 1),
            flags: rawData.reduce((acc, d) => {
                if (d.severity) {
                    acc[d.week_start] = d.severity;
                }
                return acc;
            }, {})
        };
    }

    static formatHeatmapData(rawData) {
        const labs = [...new Set(rawData.map(d => d.lab_id))].sort();
        const weeks = [...new Set(rawData.map(d => d.week_start))].sort();
        
        const data = [];
        labs.forEach((lab, y) => {
            weeks.forEach((week, x) => {
                const record = rawData.find(d => d.lab_id === lab && d.week_start === week);
                if (record) {
                    data.push({
                        x: x,
                        y: y,
                        v: record.positivity_rate || 0,
                        flagged: record.flagged || false
                    });
                }
            });
        });

        return { data, labs, weeks };
    }
}

// Initialize chart manager
let chartManager;
document.addEventListener('DOMContentLoaded', function() {
    chartManager = new ChartManager();
    
    // Handle window resize
    window.addEventListener('resize', () => {
        chartManager.resizeCharts();
    });
});

// Global chart utility functions
function createTrendChart(canvasId, data) {
    return chartManager.createTrendChart(canvasId, data);
}

function createHeatmap(canvasId, data) {
    return chartManager.createHeatmap(canvasId, data);
}

function createBarChart(canvasId, data, options = {}) {
    return chartManager.createBarChart(canvasId, data, options);
}

function createPieChart(canvasId, data, options = {}) {
    return chartManager.createPieChart(canvasId, data, options);
}

function exportChart(canvasId, filename) {
    chartManager.exportChart(canvasId, filename);
}

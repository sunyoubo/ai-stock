/**
 * ECharts chart utilities for stock analysis
 */

// Color scheme
const CHART_COLORS = {
    up: '#ef4444',
    down: '#22c55e',
    primary: '#3b82f6',
    warning: '#f59e0b',
    gray: '#9ca3af',
};

/**
 * Render K-line (candlestick) chart
 */
function renderKLineChart(containerId, data, title = '') {
    const chart = echarts.init(document.getElementById(containerId));
    const dates = data.map(d => d.date);
    const ohlc = data.map(d => [d.open, d.close, d.low, d.high]);
    const volumes = data.map(d => d.volume);

    const option = {
        title: { text: title, left: 'center', textStyle: { fontSize: 14 } },
        tooltip: {
            trigger: 'axis',
            axisPointer: { type: 'cross' },
        },
        grid: [
            { left: '10%', right: '8%', top: '10%', height: '55%' },
            { left: '10%', right: '8%', top: '72%', height: '18%' },
        ],
        xAxis: [
            { type: 'category', data: dates, gridIndex: 0, axisLabel: { show: false } },
            { type: 'category', data: dates, gridIndex: 1, axisLabel: { fontSize: 10 } },
        ],
        yAxis: [
            { scale: true, gridIndex: 0, splitLine: { lineStyle: { type: 'dashed' } } },
            { scale: true, gridIndex: 1, splitLine: { show: false }, axisLabel: { show: false } },
        ],
        dataZoom: [
            { type: 'inside', xAxisIndex: [0, 1], start: 60, end: 100 },
        ],
        series: [
            {
                name: 'K线',
                type: 'candlestick',
                data: ohlc,
                xAxisIndex: 0,
                yAxisIndex: 0,
                itemStyle: {
                    color: CHART_COLORS.up,
                    color0: CHART_COLORS.down,
                    borderColor: CHART_COLORS.up,
                    borderColor0: CHART_COLORS.down,
                },
            },
            {
                name: '成交量',
                type: 'bar',
                data: volumes,
                xAxisIndex: 1,
                yAxisIndex: 1,
                itemStyle: {
                    color: function(params) {
                        return ohlc[params.dataIndex][1] >= ohlc[params.dataIndex][0]
                            ? CHART_COLORS.up : CHART_COLORS.down;
                    }
                },
            },
        ],
    };
    chart.setOption(option);
    window.addEventListener('resize', () => chart.resize());
    return chart;
}

/**
 * Render line chart
 */
function renderLineChart(containerId, data, options = {}) {
    const chart = echarts.init(document.getElementById(containerId));
    const option = {
        title: { text: options.title || '', left: 'center', textStyle: { fontSize: 14 } },
        tooltip: { trigger: 'axis' },
        legend: { bottom: 0, data: (options.series || []).map(s => s.name) },
        grid: { left: '8%', right: '5%', top: '15%', bottom: '15%' },
        xAxis: { type: 'category', data: data.dates || [], axisLabel: { fontSize: 10 } },
        yAxis: { type: 'value', scale: true, splitLine: { lineStyle: { type: 'dashed' } } },
        series: (options.series || []).map(s => ({
            name: s.name,
            type: 'line',
            data: s.data,
            smooth: true,
            lineStyle: { width: 2 },
            ...s,
        })),
    };
    chart.setOption(option);
    window.addEventListener('resize', () => chart.resize());
    return chart;
}

/**
 * Render radar chart for industry comparison
 */
function renderRadarChart(containerId, indicators, seriesData, title = '') {
    const chart = echarts.init(document.getElementById(containerId));
    const option = {
        title: { text: title, left: 'center', textStyle: { fontSize: 14 } },
        tooltip: {},
        legend: { bottom: 0, data: seriesData.map(s => s.name) },
        radar: {
            indicator: indicators.map(i => ({ name: i.name, max: i.max || 100 })),
            radius: '60%',
        },
        series: [{
            type: 'radar',
            data: seriesData.map(s => ({
                name: s.name,
                value: s.values,
                areaStyle: { opacity: 0.1 },
            })),
        }],
    };
    chart.setOption(option);
    window.addEventListener('resize', () => chart.resize());
    return chart;
}

/**
 * Render pie chart
 */
function renderPieChart(containerId, data, title = '') {
    const chart = echarts.init(document.getElementById(containerId));
    const option = {
        title: { text: title, left: 'center', textStyle: { fontSize: 14 } },
        tooltip: { trigger: 'item', formatter: '{b}: {c} ({d}%)' },
        series: [{
            type: 'pie',
            radius: ['40%', '70%'],
            data: data,
            emphasis: { itemStyle: { shadowBlur: 10, shadowOffsetX: 0, shadowColor: 'rgba(0, 0, 0, 0.5)' } },
        }],
    };
    chart.setOption(option);
    window.addEventListener('resize', () => chart.resize());
    return chart;
}

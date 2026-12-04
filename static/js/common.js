/**
 * Common utility functions
 */

// Global layout state (mobile sidebar drawer toggle)
// Desktop (>=768px) sidebar is expanded by default; mobile is a drawer.
function appLayout() {
    return { sidebarOpen: window.innerWidth >= 768 };
}

// Format number with percentage
function formatPct(value, decimals = 2) {
    if (value === null || value === undefined) return '-';
    const num = parseFloat(value);
    const sign = num > 0 ? '+' : '';
    return sign + num.toFixed(decimals) + '%';
}

// Format large numbers
function formatNumber(num) {
    if (num === null || num === undefined) return '-';
    if (Math.abs(num) >= 1e8) return (num / 1e8).toFixed(2) + '亿';
    if (Math.abs(num) >= 1e4) return (num / 1e4).toFixed(2) + '万';
    return num.toFixed(2);
}

// Get CSS class for price change
function getChangeClass(value) {
    if (value > 0) return 'text-red-600';
    if (value < 0) return 'text-green-600';
    return 'text-gray-600';
}

// Format date
function formatDate(dateStr) {
    if (!dateStr) return '-';
    return new Date(dateStr).toLocaleDateString('zh-CN');
}

// Debounce function
function debounce(func, wait) {
    let timeout;
    return function executedFunction(...args) {
        clearTimeout(timeout);
        timeout = setTimeout(() => func.apply(this, args), wait);
    };
}

// Show toast notification
function showToast(message, type = 'info') {
    const colors = {
        info: 'bg-blue-500',
        success: 'bg-green-500',
        error: 'bg-red-500',
        warning: 'bg-yellow-500',
    };
    const toast = document.createElement('div');
    toast.className = `fixed top-4 right-4 z-50 px-6 py-3 rounded-lg text-white text-sm shadow-lg ${colors[type] || colors.info} transition-opacity duration-300`;
    toast.textContent = message;
    document.body.appendChild(toast);
    setTimeout(() => {
        toast.style.opacity = '0';
        setTimeout(() => toast.remove(), 300);
    }, 3000);
}

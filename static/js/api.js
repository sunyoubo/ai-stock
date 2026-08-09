/**
 * API fetch wrapper with JWT authentication
 */
async function fetchAPI(url, options = {}) {
    const defaultHeaders = {
        'Content-Type': 'application/json',
    };
    const config = {
        ...options,
        headers: {
            ...defaultHeaders,
            ...options.headers,
        },
        credentials: 'same-origin',
    };
    try {
        const response = await fetch(url, config);
        if (response.status === 401) {
            window.location.href = '/login';
            return null;
        }
        if (response.status === 403) {
            alert('权限不足，请联系管理员');
            return null;
        }
        if (!response.ok) {
            const error = await response.json().catch(() => ({ detail: '请求失败' }));
            throw new Error(error.detail || '请求失败');
        }
        return await response.json();
    } catch (error) {
        console.error('API Error:', error);
        throw error;
    }
}

async function apiGet(url) {
    return fetchAPI(url);
}

async function apiPost(url, data) {
    return fetchAPI(url, { method: 'POST', body: JSON.stringify(data) });
}

async function apiPut(url, data) {
    return fetchAPI(url, { method: 'PUT', body: JSON.stringify(data) });
}

async function apiDelete(url) {
    return fetchAPI(url, { method: 'DELETE' });
}

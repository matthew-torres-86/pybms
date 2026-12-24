/**
 * Shared application utilities and initialization
 */

// Theme management
function toggleTheme() {
    const html = document.documentElement;
    const current = localStorage.getItem('theme') || 'light';
    const next = current === 'light' ? 'dark' : 'light';
    
    localStorage.setItem('theme', next);
    html.classList.toggle('dark', next === 'dark');
    
    // Notify server of theme change
    fetch('/api/users/me/settings', {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ theme: next })
    }).catch(err => console.error('Theme save failed:', err));
}

// WebSocket utilities
function managedWebSocket(url, onMessage) {
    let ws = null;
    let backoff = 3000;

    function connect() {
        try {
            ws = new WebSocket(url);
            
            ws.onopen = () => {
                backoff = 3000;
                console.log('WebSocket connected');
            };
            
            ws.onmessage = (event) => {
                try {
                    const data = JSON.parse(event.data);
                    onMessage(data);
                } catch (e) {
                    console.error('Failed to parse WebSocket message:', e);
                }
            };
            
            ws.onerror = (error) => {
                console.error('WebSocket error:', error);
                ws?.close();
            };
            
            ws.onclose = () => {
                console.log(`WebSocket closed. Reconnecting in ${backoff}ms...`);
                setTimeout(connect, backoff);
                backoff = Math.min(backoff * 2, 60000);
            };
        } catch (error) {
            console.error('Failed to create WebSocket:', error);
            setTimeout(connect, backoff);
            backoff = Math.min(backoff * 2, 60000);
        }
    }

    connect();

    return {
        send: (data) => {
            if (ws?.readyState === WebSocket.OPEN) {
                ws.send(JSON.stringify(data));
            }
        },
        close: () => ws?.close()
    };
}

// API utilities
async function apiCall(method, path, body = null) {
    const options = {
        method,
        headers: {
            'Content-Type': 'application/json'
        }
    };

    if (body) {
        options.body = JSON.stringify(body);
    }

    const response = await fetch(path, options);
    
    if (!response.ok) {
        const error = await response.text();
        throw new Error(`${response.status}: ${error}`);
    }

    return await response.json();
}

// Initialize on page load
document.addEventListener('DOMContentLoaded', () => {
    console.log('dart-bms initialized');
});

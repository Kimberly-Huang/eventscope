// Injected at container startup by nginx envsubst.
// $API_URL is replaced with the value of the API_URL environment variable.
// For local dev, this file is loaded with onerror suppressed — app.js falls back to localhost:8000.
window.EVENTSCOPE_API_URL = '${API_URL}';

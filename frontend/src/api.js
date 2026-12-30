// Local development uses Vite's proxy. Deployments can override the API URL.
const API_BASE = (
  import.meta.env.VITE_API_URL ||
  (import.meta.env.DEV
    ? '/api'
    : 'https://agentic-ai-prototype-o64s.vercel.app/api')
).replace(/\/+$/, '');

// sessionStorage keeps the token to this tab and drops it when the tab closes.
const TOKEN_KEY = 'agent-session';
let starting = null;

export class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.status = status;
  }
}

async function request(path, options = {}, token) {
  let response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      ...options,
      headers: {
        ...(options.body && { 'Content-Type': 'application/json' }),
        ...(token && { Authorization: `Bearer ${token}` }),
      },
    });
  } catch {
    throw new ApiError('Unable to reach the backend. Check that it is running.', 0);
  }
  const body = response.status === 204 ? null : await response.json().catch(() => null);
  if (response.ok) return body;
  const detail = body?.detail;
  const message = Array.isArray(detail) ? detail.map((item) => item.msg).join('; ') : detail;
  throw new ApiError(message || `Request failed (HTTP ${response.status}).`, response.status);
}

async function getToken() {
  const saved = sessionStorage.getItem(TOKEN_KEY);
  if (saved) return saved;
  // Share one request if two components ask at the same moment.
  starting ??= request('/session', { method: 'POST' })
    .then(({ token }) => {
      sessionStorage.setItem(TOKEN_KEY, token);
      return token;
    })
    .finally(() => { starting = null; });
  return starting;
}

async function withSession(path, options) {
  const token = await getToken();
  try {
    return await request(path, options, token);
  } catch (error) {
    if (error.status === 401 && sessionStorage.getItem(TOKEN_KEY) === token) {
      sessionStorage.removeItem(TOKEN_KEY);
    }
    throw error;
  }
}

export const sendMessage = (message) =>
  withSession('/chat', { method: 'POST', body: JSON.stringify({ message }) });

export const readSession = () => withSession('/session');

export async function endSession() {
  const token = sessionStorage.getItem(TOKEN_KEY);
  if (!token) return;
  try {
    await request('/session', { method: 'DELETE' }, token);
  } catch (error) {
    if (error.status !== 401) throw error; // 401 means it is already gone.
  }
  sessionStorage.removeItem(TOKEN_KEY);
}

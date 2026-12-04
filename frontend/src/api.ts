const API = (import.meta as any).env?.VITE_API_URL || 'http://localhost:5000/api';

export type SessionUser = {
  _id: string;
  name: string;
  email: string;
  role: 'farmer' | 'veterinarian' | 'admin';
  status: string;
};

export function token() {
  return localStorage.getItem('fg_token') || '';
}

export function currentUser(): SessionUser | null {
  try {
    const raw = localStorage.getItem('fg_user');
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

export function setSession(accessToken: string, user: SessionUser) {
  localStorage.setItem('fg_token', accessToken);
  localStorage.setItem('fg_user', JSON.stringify(user));
}

export function setStoredUser(user: SessionUser) {
  localStorage.setItem('fg_user', JSON.stringify(user));
}

export function logout() {
  localStorage.removeItem('fg_token');
  localStorage.removeItem('fg_user');
}

export async function api(path: string, options: RequestInit = {}) {
  const headers: Record<string, string> = { ...(options.headers as Record<string, string> || {}) };
  if (!(options.body instanceof FormData)) headers['Content-Type'] = 'application/json';
  if (token()) headers.Authorization = `Bearer ${token()}`;

  const response = await fetch(API + path, { ...options, headers });
  const data = await response.json().catch(() => ({}));

  if (!response.ok) {
    const message = data.error || data.msg || `Request failed: ${response.status}`;
    if (response.status === 401) {
      logout();
      window.dispatchEvent(new CustomEvent('fg:auth-expired', { detail: message }));
    }
    throw new Error(message);
  }
  return data;
}


export async function downloadApiFile(path: string, fallbackName: string) {
  const headers: Record<string, string> = {};
  if (token()) headers.Authorization = `Bearer ${token()}`;

  const response = await fetch(API + path, { headers });
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    const message = data.error || data.msg || `Request failed: ${response.status}`;
    if (response.status === 401) {
      logout();
      window.dispatchEvent(new CustomEvent('fg:auth-expired', { detail: message }));
    }
    throw new Error(message);
  }

  const blob = await response.blob();
  const contentDisposition = response.headers.get('content-disposition') || '';
  const match = contentDisposition.match(/filename\*?=(?:UTF-8''|\")?([^\";]+)/i);
  const filename = match ? decodeURIComponent(match[1].replace(/\"/g, '').trim()) : fallbackName;
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

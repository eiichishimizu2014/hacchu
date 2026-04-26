const rawBase = import.meta.env.VITE_API_BASE_URL;

function normalizeBaseUrl(base: string): string {
  const trimmed = base.trim();
  if (!trimmed) return '';
  return trimmed.endsWith('/') ? trimmed.slice(0, -1) : trimmed;
}

const configuredBase = typeof rawBase === 'string' ? normalizeBaseUrl(rawBase) : '';

export function apiUrl(path: string): string {
  const p = path.startsWith('/') ? path : `/${path}`;
  return configuredBase ? `${configuredBase}${p}` : p;
}


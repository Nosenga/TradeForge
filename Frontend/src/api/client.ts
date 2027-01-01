import axios, { type AxiosRequestConfig, type AxiosResponse } from 'axios';

// Set VITE_API_URL in Frontend/.env (e.g. http://127.0.0.1:8001) to use another port.
const API_BASE_URL = import.meta.env.VITE_API_URL || `http://${window.location.hostname}:8000`;

const api = axios.create({
  baseURL: API_BASE_URL,
  headers: {
    'Content-Type': 'application/json',
  },
});

// Add JWT token to requests if available
api.interceptors.request.use((config) => {
  const token = localStorage.getItem('access_token');
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

const SLOW = 30_000;                    // a page that isn't there after 30 seconds won't come: say so instead of loading for ever
const RETRY = [1000, 2000, 3000, 4000];  // TradeForge restarts in about 5 seconds: wait for it instead of showing an error

/** What the pages showed last, so they come back at once. Emptied when you log out. */
export const kept = new Map<string, any>();

/** Told when the login has run out. */
export const onSignedOut: { run: () => void } = { run: () => {} };

api.interceptors.response.use(undefined, async (err) => {
  const c = err.config as (AxiosRequestConfig & { tries?: number }) | undefined;
  if (err.response?.status === 401 && !c?.url?.includes('/auth/')) onSignedOut.run();
  // No answer at all. Only reading is tried again: an order must never be sent twice.
  const wait = RETRY[c?.tries ?? 0];
  if (c && c.method === 'get' && err.code === 'ERR_NETWORK' && wait) {
    await new Promise((r) => setTimeout(r, wait));
    return api.request({ ...c, tries: (c.tries ?? 0) + 1 } as AxiosRequestConfig);
  }
  throw err;
});

// Two parts of a page that ask for the same thing at the same moment share one answer.
const asking = new Map<string, Promise<AxiosResponse>>();
const ask = api.get.bind(api);
api.get = ((url: string, config?: AxiosRequestConfig) => {
  if (config) return ask(url, config);
  const key = `${localStorage.getItem('access_token')} ${url}`;
  const now = asking.get(key) ?? ask(url, { timeout: SLOW }).finally(() => { if (asking.get(key) === now) asking.delete(key); });
  asking.set(key, now);
  return now;
}) as typeof api.get;
// After a change the next question needs a new answer.
for (const m of ['post', 'put', 'patch', 'delete'] as const) {
  const send = api[m].bind(api) as (...a: any[]) => Promise<any>;
  (api as any)[m] = (...a: any[]) => send(...a).finally(() => asking.clear());
}

export default api;

// Auth endpoints
export const auth = {
  register: (data: { username: string; email: string; password: string; full_name?: string }) =>
    api.post('/api/v1/auth/register', data),
  
  login: (data: { username: string; password: string }) =>
    api.post('/api/v1/auth/login', data),
  
  me: () => api.get('/api/v1/auth/me'),
};

// Signal endpoints
export const signals = {
  getSignal: (symbol: string, timeframe: string = '1h') =>
    api.get(`/api/v1/signals/${symbol}?timeframe=${timeframe}`),
  
  getMultiSignals: (symbols: string[], timeframe: string = '1h') =>
    api.get(`/api/v1/signals/multi?symbols=${symbols.join(',')}&timeframe=${timeframe}`),
};

// Market data endpoints
export const marketData = {
  getOHLCV: (symbol: string, interval: string = '1h', limit: number = 100) =>{

    const adjustedLimit = interval === '1d' ? Math.min(limit, 90) : limit;
     return api.get(`/api/v1/market-data/${symbol}?interval=${interval}&limit=${adjustedLimit}`);
  },
  
  getLatest: (symbol: string) =>
    api.get(`/api/v1/market-data/${symbol}/latest`),
};

// Trading endpoints
export const trading = {
  // Place a manual order
  placeOrder: (data: {
    symbol: string;
    action: string;
    lot_size: number;
    stop_loss?: number;
    take_profit?: number;
  }) => api.post('/api/v1/trade/order', data),
  
  // Get all orders
  getOrders: (status?: string) => 
    api.get(`/api/v1/trade/orders${status ? `?status=${status}` : ''}`),
  
  // Get open positions
  getPositions: () => api.get('/api/v1/trade/positions'),

  closePosition: (positionId: string) =>
    api.post(`/api/v1/trade/close/${positionId}`),
  cleanup: () => api.post('/api/v1/trade/cleanup'),
};

// Bot endpoints
export const bots = {
  // Create a new bot
  create: (data: {
    strategy_id: number;
    symbol: string;
    timeframe: string;
    lot_size: number;
    risk_percent: number;
    stop_loss_pips: number;
    take_profit_pips: number;
    min_confidence: number;
    execution_mode?: 'PAPER' | 'MT5';
    stop_mode?: 'PIPS' | 'ATR';
    atr_mult?: number;
    risk_reward?: number;
    max_spread_atr?: number | null;
  }) => api.post('/api/v1/bots/create', data),
  
  // Start a bot
  start: (botId: number) => api.post(`/api/v1/bots/${botId}/start`),
  
  // Stop a bot
  stop: (botId: number) => api.post(`/api/v1/bots/${botId}/stop`),

  // Delete a bot
  delete: (botId: number) => api.delete(`/api/v1/bots/${botId}`),
  
  // Get all bots
  getAll: () => api.get('/api/v1/bots'),
};

// Dashboard endpoint
export const dashboard = {
  getSummary: () => api.get('/api/v1/dashboard'),
};

export const marketOverview = {
  get: () => api.get('/api/v1/market-overview'),
};

export const marketStatus = {
  get: () => api.get('/api/v1/market-status'),
};

export const account = {
  get: () => api.get('/api/v1/account'),
  reset: (newBalance?: number) => 
    api.post(`/api/v1/account/reset${newBalance ? `?new_balance=${newBalance}` : ''}`),
};

export const mt5 = {
  status: () => api.get('/api/v1/mt5/status'),
  closeAll: () => api.post('/api/v1/mt5/close-all'),
  symbols: (search: string = '') => api.get(`/api/v1/mt5/symbols?search=${encodeURIComponent(search)}`),
};

// Day Desk: today's plan, lot size, journal and strategy lab (MT5 owner only)
export const desk = {
  today: () => api.get('/api/v1/desk/today'),
  live: () => api.get('/api/v1/desk/live'),
  flow: (symbol: string, minutes: number) => api.get(`/api/v1/desk/flow?symbol=${symbol}&minutes=${minutes}`),
  chart: (symbol: string, minutes: number) => api.get(`/api/v1/desk/chart?symbol=${symbol}&minutes=${minutes}`),
  practice: (symbol: string, hours: number) => api.get(`/api/v1/desk/practice?symbol=${symbol}&hours=${hours}`),
  replays: () => api.get('/api/v1/desk/replay'),
  startReplay: (data: { symbol: string; at: number | null; hide_date: boolean; balance: number; risk_percent: number }) => api.post('/api/v1/desk/replay', data),
  replayCandles: (symbol: string, base: number, at: number, more = false) => api.get(`/api/v1/desk/replay/candles?symbol=${symbol}&base=${base}&at=${at}&more=${more}`),
  saveReplay: (id: string, data: object) => api.patch(`/api/v1/desk/replay/${id}`, data),
  removeReplay: (id: string) => api.delete(`/api/v1/desk/replay/${id}`),
  learn: () => api.get('/api/v1/desk/learn'),
  findLessons: () => api.post('/api/v1/desk/learn/find'),
  hideLesson: (id: string, hidden: boolean) => api.patch(`/api/v1/desk/learn/${encodeURIComponent(id)}`, { hidden }),
  testAlert: () => api.post('/api/v1/desk/alerts/test'),
  saveSettings: (data: object) => api.put('/api/v1/desk/settings', data),
  startChallenge: () => api.post('/api/v1/desk/challenge'),
  nextPhase: () => api.post('/api/v1/desk/challenge/next'),
  stopChallenge: () => api.delete('/api/v1/desk/challenge'),
  lot: (data: { symbol: string; side: string; stop: number; split: string; entry?: number }) => api.post('/api/v1/desk/lot', data),
  journal: (days: number = 90) => api.get(`/api/v1/desk/journal?days=${days}`),
  learned: () => api.get('/api/v1/desk/learned'),
  tag: (data: { ids: number[]; setup?: string | null; flow?: string | null; followed_plan?: boolean | null; note?: string | null }) =>
    api.patch('/api/v1/desk/journal', data),
  lab: () => api.get('/api/v1/desk/lab'),
  runLab: () => api.post('/api/v1/desk/lab/run'),
  findStrategies: () => api.post('/api/v1/desk/lab/find'),
  readStrategy: (text: string) => api.post('/api/v1/desk/lab/read', { text }),
  classic: () => api.get('/api/v1/desk/classic'),
  setClassic: (on: boolean) => api.post('/api/v1/desk/classic', { on }),
};

export const news = {
  get: (category: string = 'forex', limit: number = 5) => 
    api.get(`/api/v1/news?category=${category}&limit=${limit}`),
};
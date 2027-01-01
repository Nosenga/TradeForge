import { lazy, useEffect } from 'react';
import { BrowserRouter, Navigate, Routes, Route } from 'react-router-dom';
import { Toaster } from 'react-hot-toast';
import { AuthProvider } from './context/AuthContext';
import Layout from './components/Layout';
import ProtectedRoute from './components/ProtectedRoute';
import Login from './pages/Login';
import Register from './pages/Register';
import Desk from './pages/Desk';

// Loaded when you open them, so the first page doesn't wait for the other eight.
const PAGES = {
  Dashboard: () => import('./pages/Dashboard'),
  Strategies: () => import('./pages/Strategies'),
  Chart: () => import('./pages/Chart'),
  Replay: () => import('./pages/Replay'),
  BotChart: () => import('./pages/BotChart'),
  Backtest: () => import('./pages/Backtest'),
  Trading: () => import('./pages/Trading'),
  Learn: () => import('./pages/Learn'),
  Classic: () => import('./pages/Classic'),
};
const Dashboard = lazy(PAGES.Dashboard);
const Strategies = lazy(PAGES.Strategies);
const Chart = lazy(PAGES.Chart);
const Replay = lazy(PAGES.Replay);
const BotChart = lazy(PAGES.BotChart);
const Backtest = lazy(PAGES.Backtest);
const Trading = lazy(PAGES.Trading);
const Learn = lazy(PAGES.Learn);
const Classic = lazy(PAGES.Classic);

function App() {
  // Fetch the two you use most as soon as the first page stands, so a click is instant.
  useEffect(() => {
    const t = setTimeout(() => { PAGES.Chart().catch(() => {}); PAGES.Learn().catch(() => {}); }, 2500);
    return () => clearTimeout(t);
  }, []);
  return (
    <BrowserRouter>
      <AuthProvider>
        {/* ✅ Add Toaster */}
        <Toaster
          position="top-right"
          toastOptions={{
            style: {
              background: '#12121a',
              color: '#f8fafc',
              border: '1px solid #1f1f2e',
              borderRadius: '12px',
              padding: '12px 16px',
              fontSize: '14px',
              fontWeight: '500',
              boxShadow: '0 8px 32px rgba(0, 0, 0, 0.4)',
            },
            success: {
              iconTheme: { primary: '#00e676', secondary: '#0b0b0c' },
              style: {
                background: '#12121a',
                border: '1px solid rgba(0, 230, 118, 0.3)',
              },
            },
            error: {
              iconTheme: { primary: '#ff3d57', secondary: '#0b0b0c' },
              style: {
                background: '#12121a',
                border: '1px solid rgba(255, 61, 87, 0.3)',
              },
            },
          }}
        />
        <Routes>
          <Route path="/login" element={<Login />} />
          <Route path="/register" element={<Register />} />
          <Route element={<Layout />}>
            <Route path="/" element={<ProtectedRoute><Desk /></ProtectedRoute>} />
            <Route path="/journal" element={<ProtectedRoute><Desk view="journal" /></ProtectedRoute>} />
            <Route path="/lab" element={<ProtectedRoute><Desk view="lab" /></ProtectedRoute>} />
            <Route path="/desk" element={<Navigate to="/" replace />} />
            {/* Classic: the first TradeForge */}
            <Route path="/classic" element={<ProtectedRoute><Classic /></ProtectedRoute>} />
            <Route path="/dashboard" element={<ProtectedRoute><Dashboard /></ProtectedRoute>} />
            <Route path="/strategies" element={<ProtectedRoute><Strategies /></ProtectedRoute>} />
            <Route path="/chart" element={<ProtectedRoute><Chart /></ProtectedRoute>} />
            <Route path="/replay" element={<ProtectedRoute><Replay /></ProtectedRoute>} />
            <Route path="/bot-chart" element={<ProtectedRoute><BotChart /></ProtectedRoute>} />
            <Route path="/backtest" element={<ProtectedRoute><Backtest /></ProtectedRoute>} />
            <Route path="/trading" element={<ProtectedRoute><Trading /></ProtectedRoute>} />
            <Route path="/learn" element={<ProtectedRoute><Learn /></ProtectedRoute>} />
          </Route>
        </Routes>
      </AuthProvider>
    </BrowserRouter>
  );
}

export default App;
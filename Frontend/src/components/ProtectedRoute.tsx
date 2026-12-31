import React from 'react';
import { Navigate } from 'react-router-dom';
import { Loading } from './life';
import { useAuth } from '../context/AuthContext';

interface ProtectedRouteProps {
  children: React.ReactNode;
}

const ProtectedRoute: React.FC<ProtectedRouteProps> = ({ children }) => {
  const { isAuthenticated, isLoading, noAnswer } = useAuth();

  if (isLoading) {
    return noAnswer
      ? <div className="p-8 text-center text-text-secondary" role="status">TradeForge isn't answering yet. It may still be starting. Trying again…</div>
      : <Loading />;
  }

  if (!isAuthenticated) {
    return <Navigate to="/login" replace />;
  }

  return <>{children}</>;
};

export default ProtectedRoute;
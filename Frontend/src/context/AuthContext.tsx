import React, { createContext, useContext, useState, useEffect } from 'react';
import { auth, kept, onSignedOut } from '../api/client';

interface User {
  id: number;
  username: string;
  email: string;
  full_name: string | null;
  is_active: boolean;
}

interface AuthContextType {
  user: User | null;
  token: string | null;
  login: (username: string, password: string) => Promise<void>;
  register: (data: { username: string; email: string; password: string; full_name?: string }) => Promise<void>;
  logout: () => void;
  isAuthenticated: boolean;
  isLoading: boolean;
  noAnswer: boolean;          // the backend can't be reached (yet)
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [user, setUser] = useState<User | null>(null);
  const [token, setToken] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [noAnswer, setNoAnswer] = useState(false);

  useEffect(() => {
    onSignedOut.run = logout;
    const storedToken = localStorage.getItem('access_token');
    if (storedToken) {
      setToken(storedToken);
      fetchUser();
    } else {
      setIsLoading(false);
    }
  }, []);

  const fetchUser = async () => {
    try {
      const response = await auth.me();
      setUser(response.data);
      setNoAnswer(false);
    } catch (err: any) {
      // Only a refused login logs you out. A backend that is restarting or slow is asked again.
      const status = err?.response?.status;
      if (status !== 401 && status !== 403) {
        setNoAnswer(true);
        setTimeout(() => { if (localStorage.getItem('access_token')) fetchUser(); }, 3000);
        return;
      }
      logout();
    }
    setIsLoading(false);
  };

  const login = async (username: string, password: string) => {
    const response = await auth.login({ username, password });
    localStorage.setItem('access_token', response.data.access_token);
    setToken(response.data.access_token);
    await fetchUser();
  };

  const register = async (data: { username: string; email: string; password: string; full_name?: string }) => {
    await auth.register(data);
  };

  const logout = () => {
    localStorage.removeItem('access_token');
    setToken(null);
    setUser(null);
    setNoAnswer(false);
    setIsLoading(false);
    kept.clear();
  };

  return (
    <AuthContext.Provider value={{
      user,
      token,
      login,
      register,
      logout,
      isAuthenticated: !!user,
      isLoading,
      noAnswer,
    }}>
      {children}
    </AuthContext.Provider>
  );
};

export const useAuth = () => {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error('useAuth must be used within an AuthProvider');
  }
  return context;
};
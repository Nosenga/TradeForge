import React, { Suspense, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { Outlet, Link, useNavigate, useLocation } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import { 
  Archive, 
  CandlestickChart, 
  BookOpenCheck, 
  LineChart, 
  FlaskConical, 
  BookOpen, 
  Crosshair, 
  History, 
  LogOut, 
  Menu, 
  X 
} from 'lucide-react';
import Footer from './Footer';
import Logo from './Logo';
import ForgeBackdrop from './ForgeBackdrop';
import PageGuard from './PageGuard';
import { Loading } from './life';

const Layout: React.FC = () => {
  const { user, logout, isAuthenticated } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  const handleLogout = () => {
    logout();
    navigate('/login');
  };

  const navItems = [
    { path: '/', label: 'Day Desk', icon: Crosshair },
    { path: '/journal', label: 'Journal', icon: BookOpenCheck },
    { path: '/lab', label: 'Strategy lab', icon: FlaskConical },
    { path: '/chart', label: 'Charts', icon: LineChart },
    { path: '/replay', label: 'Replay', icon: History },
    { path: '/learn', label: 'Learn', icon: BookOpen },
    { path: '/classic', label: 'Classic', icon: Archive },
  ];

  const classicPages = ['/classic', '/dashboard', '/strategies', '/backtest', '/trading', '/bot-chart'];
  const isActive = (path: string) =>
    path === '/classic' ? classicPages.includes(location.pathname) : location.pathname === path;

  // The line under the menu glides to the page you open.
  const menu = useRef<HTMLDivElement>(null);
  const [glide, setGlide] = useState({ left: 0, width: 0 });
  useLayoutEffect(() => {
    const place = () => {
      const on = menu.current?.querySelector<HTMLElement>('[aria-current="page"]');
      setGlide(on ? { left: on.offsetLeft, width: on.offsetWidth } : { left: 0, width: 0 });
    };
    place();
    document.fonts?.ready.then(place);
    window.addEventListener('resize', place);
    return () => window.removeEventListener('resize', place);
  }, [location.pathname, isAuthenticated]);

  // The moving background can be switched off, and stays off.
  const [moving, setMoving] = useState(() => localStorage.getItem('tf-background') !== 'off');
  useEffect(() => {
    document.body.classList.toggle('tf-still', !moving);
    localStorage.setItem('tf-background', moving ? 'on' : 'off');
  }, [moving]);
  const backgroundButton = (
    <button onClick={() => setMoving(!moving)} aria-pressed={moving} title={moving ? 'Hide the moving background' : 'Show the moving background'} aria-label="Moving background"
      className={`p-2 rounded-lg border border-trade-border transition-colors hover:text-text-primary ${moving ? 'text-trade-blue bg-trade-blue/10' : 'text-text-tertiary'}`}>
      <CandlestickChart className="w-4 h-4" />
    </button>
  );

  const closeMobileMenu = () => setMobileMenuOpen(false);

  return (
    <div className="tf-app min-h-screen">
      <ForgeBackdrop />
      {/* Navbar */}
      <nav className="sticky top-0 z-50 border-b border-trade-border/50 backdrop-blur-xl bg-trade-bg/80">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 py-4">
          <div className="flex justify-between items-center">
            {/* Logo + Desktop Nav */}
            <div className="flex items-center gap-4 lg:gap-8">
              <Link to="/" className="flex items-center">
                <Logo size="md" />
              </Link>

              {isAuthenticated && (
                <div ref={menu} className="hidden min-[1180px]:flex items-center gap-1 relative">
                  <span className="tf-glide" style={glide} />
                  {navItems.map((item) => {
                    const Icon = item.icon;
                    const active = isActive(item.path);
                    return (
                      <Link
                        key={item.path}
                        to={item.path}
                        aria-current={active ? 'page' : undefined}
                        className={`flex items-center gap-2 px-3 py-2 rounded-lg whitespace-nowrap text-sm font-medium transition-all duration-200 ${
                          active
                            ? 'text-text-primary'
                            : 'text-text-secondary hover:text-text-primary hover:bg-trade-card'
                        }`}
                      >
                        <Icon className="w-4 h-4" />
                        {item.label}
                      </Link>
                    );
                  })}
                </div>
              )}
            </div>

            {/* Desktop User Menu */}
            <div className="hidden min-[1180px]:flex items-center gap-4">
              {isAuthenticated ? (
                <>
                  {backgroundButton}
                  <div className="flex items-center gap-3">
                    <div className="w-8 h-8 rounded-full bg-gradient-primary flex items-center justify-center text-white text-sm font-bold shadow-glow-blue">
                      {user?.username?.[0]?.toUpperCase()}
                    </div>
                    <span className="hidden xl:inline text-text-primary text-sm font-medium">
                      {user?.username}
                    </span>
                  </div>
                  <button
                    onClick={handleLogout}
                    className="flex items-center gap-2 px-4 py-2 text-sm font-medium text-trade-red bg-trade-red/10 rounded-lg hover:bg-trade-red/20 transition-all border border-trade-red/20"
                  >
                    <LogOut className="w-4 h-4" />
                    Logout
                  </button>
                </>
              ) : (
                <div className="flex gap-2">
                  <Link to="/login" className="btn-ghost">Login</Link>
                  <Link to="/register" className="btn-primary">Register</Link>
                </div>
              )}
            </div>

            {/* Mobile Menu Toggle */}
            {isAuthenticated && (
              <button
                onClick={() => setMobileMenuOpen(!mobileMenuOpen)}
                className="min-[1180px]:hidden p-2 text-text-primary hover:bg-trade-card rounded-lg transition"
                aria-label="Toggle menu"
              >
                {mobileMenuOpen ? <X className="w-6 h-6" /> : <Menu className="w-6 h-6" />}
              </button>
            )}
          </div>
        </div>

        {/* Mobile Menu */}
        {isAuthenticated && mobileMenuOpen && (
          <div className="min-[1180px]:hidden border-t border-trade-border/50 bg-trade-bg/95 backdrop-blur-xl animate-fade-in">
            <div className="px-4 py-4 space-y-1">
              {navItems.map((item) => {
                const Icon = item.icon;
                const active = isActive(item.path);
                return (
                  <Link
                    key={item.path}
                    to={item.path}
                    onClick={closeMobileMenu}
                    className={`flex items-center gap-3 px-4 py-3 rounded-lg text-sm font-medium transition-all ${
                      active
                        ? 'bg-trade-blue/10 text-trade-blue'
                        : 'text-text-secondary hover:text-text-primary hover:bg-trade-card'
                    }`}
                  >
                    <Icon className="w-5 h-5" />
                    {item.label}
                  </Link>
                );
              })}

              <div className="pt-4 mt-4 border-t border-trade-border/50 flex items-center justify-between">
                <div className="flex items-center gap-3">
                  <div className="w-9 h-9 rounded-full bg-gradient-primary flex items-center justify-center text-white text-sm font-bold">
                    {user?.username?.[0]?.toUpperCase()}
                  </div>
                  <span className="text-text-primary text-sm font-medium">
                    {user?.username}
                  </span>
                </div>
                {backgroundButton}
                <button
                  onClick={handleLogout}
                  className="flex items-center gap-2 px-3 py-2 text-sm font-medium text-trade-red bg-trade-red/10 rounded-lg"
                >
                  <LogOut className="w-4 h-4" />
                  Logout
                </button>
              </div>
            </div>
          </div>
        )}
      </nav>

      {/* Page Content */}
      <main className="max-w-7xl mx-auto px-4 sm:px-6 py-6 sm:py-8 animate-fade-in">
        <PageGuard key={location.pathname}><Suspense fallback={<Loading />}><Outlet /></Suspense></PageGuard>
      </main>

      {/* ✅ Footer */}
      <Footer />
    </div>
  );
};

export default Layout;
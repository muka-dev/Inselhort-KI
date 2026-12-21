import { useEffect, useState } from 'react';
import { Navigate, Outlet } from 'react-router';
import { getAuthStatus } from '../lib/session';

/** Leitet auf /login um, wenn der Server Anmeldung verlangt und keine Sitzung besteht.
 *  Ist der Login aus (404/nicht erreichbar), wird nichts geändert. */
export function RequireLogin() {
  const [state, setState] = useState<'pending' | 'ok' | 'login'>('pending');

  useEffect(() => {
    let alive = true;
    getAuthStatus().then((st) => {
      if (alive) setState(st.loginEnabled && !st.authenticated ? 'login' : 'ok');
    });
    return () => { alive = false; };
  }, []);

  if (state === 'pending') {
    return (
      <div className="h-full w-full flex items-center justify-center text-sm" style={{ color: 'var(--color-text-secondary)' }}>
        Verbinde …
      </div>
    );
  }
  if (state === 'login') return <Navigate to="/login" replace />;
  return <Outlet />;
}

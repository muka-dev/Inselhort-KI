import type deAuth from '../de/auth';

// Passkey sign-in and recovery with the API key.
const en: Record<keyof typeof deAuth, string> = {
  'auth.login.title': 'Sign in',
  'auth.login.intro': 'Sign in with your passkey, for example your security key.',
  'auth.login.passkey': 'Sign in with passkey',
  'auth.login.fallbackToggle': 'Sign in with API key',
  'auth.login.fallbackHint': 'The API key is the recovery path if a security key is lost.',
  'auth.login.fallbackLabel': 'API key',
  'auth.login.fallbackSubmit': 'Sign in',
  'auth.error.wrongKey': 'The API key is wrong.',
  'auth.error.cancelled': 'Sign-in was cancelled.',
  'auth.error.unsupported': 'This browser does not support passkeys. The interface needs a secure connection (HTTPS).',
  'auth.error.generic': 'Sign-in failed. Please try again.',
  'auth.settings.title': 'Passkeys',
  'auth.settings.description': 'Sign in with a security key or a device passkey. The API key stays the recovery path.',
  'auth.settings.disabled': 'Passkeys are not set up on this device (origin address missing).',
  'auth.settings.needKey': 'Set an API key first. Without one there would be no way in after a lost key.',
  'auth.settings.none': 'No passkey set up yet.',
  'auth.settings.labelPlaceholder': 'Name, e.g. Stick chief',
  'auth.settings.add': 'Add passkey',
  'auth.settings.remove': 'Remove',
  'auth.settings.createdAt': 'set up on {date}',
  'auth.settings.logout': 'Sign out',
  'auth.settings.adding': 'Setting up …',
};

export default en;

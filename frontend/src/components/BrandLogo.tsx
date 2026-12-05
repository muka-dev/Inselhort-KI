import { BRAND_NAME } from '../lib/brand';

/** InselHort-Wortbildmarke; wechselt per CSS zwischen hellem und dunklem Theme. */
export function BrandLogo({ height = 28, className = '' }: { height?: number; className?: string }) {
  return (
    <span className={`inline-flex items-center ${className}`}>
      <img src="/brand/logo.png" alt={BRAND_NAME} height={height} style={{ height, width: 'auto' }} className="brand-logo-light" />
      <img src="/brand/logo-dark.png" alt={BRAND_NAME} height={height} style={{ height, width: 'auto' }} className="brand-logo-dark" />
    </span>
  );
}

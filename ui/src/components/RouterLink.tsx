import { forwardRef, type AnchorHTMLAttributes } from 'react';
import { Link } from 'react-router-dom';

/**
 * Lets every Astryx link and button with an href navigate through React Router.
 * Absolute URLs, hash links and new-tab links stay plain anchors.
 */
export const RouterLink = forwardRef<HTMLAnchorElement, AnchorHTMLAttributes<HTMLAnchorElement>>(
  function RouterLink({ href = '', target, ...rest }, ref) {
    const isInternal = href.startsWith('/') && !href.startsWith('//') && target !== '_blank';
    if (!isInternal) {
      return <a ref={ref} href={href} target={target} {...rest} />;
    }
    return <Link ref={ref} to={href} {...rest} />;
  },
);

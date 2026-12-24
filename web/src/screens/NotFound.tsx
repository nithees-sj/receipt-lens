import { ButtonLink } from '../components/Button';
import page from './Page.module.css';

export function NotFound() {
  return (
    <div className={`${page.page} ${page.narrow}`}>
      <h1>We could not find that page</h1>
      <p className={page.lead}>The link may be old or mistyped.</p>
      <div className={page.actions}>
        <ButtonLink href="/" variant="primary">
          Go to the start page
        </ButtonLink>
      </div>
    </div>
  );
}

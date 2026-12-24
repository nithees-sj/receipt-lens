import type { ReactNode } from 'react';
import {
  Button as AriaButton,
  Link as AriaLink,
  type ButtonProps,
  type LinkProps,
} from 'react-aria-components';
import styles from './Button.module.css';
import { Icon, type IconName } from './Icon';

type Variant = 'primary' | 'secondary' | 'quiet' | 'danger';

interface Look {
  variant?: Variant;
  icon?: IconName;
  /** For icon-only buttons: the words a screen reader says. */
  iconLabel?: string;
  full?: boolean;
  children?: ReactNode;
}

function classes({ variant = 'secondary', iconLabel, full }: Look): string {
  return [styles.button, styles[variant], iconLabel && styles.iconOnly, full && styles.full]
    .filter(Boolean)
    .join(' ');
}

function Content({ icon, iconLabel, children }: Look) {
  return (
    <>
      {icon && <Icon name={icon} label={iconLabel} />}
      {children}
    </>
  );
}

export function Button({
  variant,
  icon,
  iconLabel,
  full,
  children,
  ...props
}: Look & Omit<ButtonProps, 'children' | 'className'>) {
  return (
    <AriaButton {...props} aria-label={iconLabel} className={classes({ variant, iconLabel, full })}>
      <Content icon={icon} iconLabel={iconLabel}>
        {children}
      </Content>
    </AriaButton>
  );
}

/** A link that looks like a button, for actions that go to another page. */
export function ButtonLink({
  variant,
  icon,
  full,
  children,
  ...props
}: Look & Omit<LinkProps, 'children' | 'className'>) {
  return (
    <AriaLink {...props} className={classes({ variant, full })}>
      <Content icon={icon}>{children}</Content>
    </AriaLink>
  );
}

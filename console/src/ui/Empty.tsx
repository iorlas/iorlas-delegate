import type { ReactNode } from 'react';
import { Icon, type IconName } from '../icons';
export function Empty({
  children,
  icon = 'quiet',
  action,
}: {
  children: ReactNode;
  icon?: IconName;
  action?: ReactNode;
}) {
  return (
    <p className="muted empty-small">
      <Icon name={icon} />
      {children}
      {action && <> {action}</>}
    </p>
  );
}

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
    <p className="px-3 py-1 text-sm text-dim">
      <Icon name={icon} />
      {children}
      {action && <> {action}</>}
    </p>
  );
}

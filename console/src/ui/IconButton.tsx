import type { ComponentProps } from 'react';
import { Icon, type IconName } from '../icons';
type Props = Omit<ComponentProps<'button'>, 'children'> & { icon: IconName; label: string };
export function IconButton({ icon, label, ...props }: Props) {
  return <button type="button" {...props} aria-label={label} title={label}><Icon name={icon}/></button>;
}

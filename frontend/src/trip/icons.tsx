import { Icon } from '../app/icons';
import type { ComponentProps } from 'react';

type IconProps = Omit<ComponentProps<typeof Icon>, 'children'>;

export const SwapVertical = (props: IconProps) => (
  <Icon {...props}>
    <path d="M7 15V4M4 7l3-3 3 3M13 5v11M10 13l3 3 3-3" />
  </Icon>
);

export const Check = (props: IconProps) => (
  <Icon {...props}>
    <path d="M4.5 10.5l3.5 3.5 7.5-8" />
  </Icon>
);

export const AlertCircle = (props: IconProps) => (
  <Icon {...props}>
    <circle cx="10" cy="10" r="7.25" />
    <path d="M10 6.25v4.5M10 13.5v.25" />
  </Icon>
);

export const Info = (props: IconProps) => (
  <Icon {...props}>
    <circle cx="10" cy="10" r="7.25" />
    <path d="M10 9.25v4.5M10 6.5v.25" />
  </Icon>
);

export const Clock = (props: IconProps) => (
  <Icon {...props}>
    <circle cx="10" cy="10" r="7.25" />
    <path d="M10 6v4l2.5 1.5" />
  </Icon>
);

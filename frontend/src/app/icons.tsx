import type { ReactNode, SVGProps } from 'react';

type IconProps = Omit<SVGProps<SVGSVGElement>, 'children'>;

// Decorative 20×20 line icons in currentColor; the control next to each one carries the text.
export function Icon({ children, ...props }: IconProps & { readonly children: ReactNode }) {
  return (
    <svg
      viewBox="0 0 20 20"
      width="20"
      height="20"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.6"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
      {...props}
    >
      {children}
    </svg>
  );
}

export const ChevronLeft = (props: IconProps) => (
  <Icon {...props}>
    <path d="M12 5l-5 5 5 5" />
  </Icon>
);

export const ChevronRight = (props: IconProps) => (
  <Icon {...props}>
    <path d="M8 5l5 5-5 5" />
  </Icon>
);

export const ArrowRight = (props: IconProps) => (
  <Icon {...props}>
    <path d="M4 10h11M11 6l4 4-4 4" />
  </Icon>
);

export const MapOff = (props: IconProps) => (
  <Icon {...props}>
    <path d="M3 3l14 14" />
    <path d="M7.5 4.2L12.5 6l4.5-1.8v9.6" />
    <path d="M17 16.3l-4.5 1.7-5-1.8L3 18V6.2l1.8-.7" />
    <path d="M7.5 4.2v4.3M12.5 6v3.3M7.5 11.5V16" />
  </Icon>
);

export const Layers = (props: IconProps) => (
  <Icon {...props}>
    <path d="M10 3l7 4-7 4-7-4 7-4z" />
    <path d="M3 11l7 4 7-4" />
  </Icon>
);

/** The product mark: a route with a checkpoint, on an ink tile. */
export function Mark(props: IconProps) {
  return (
    <svg viewBox="0 0 28 28" width="28" height="28" aria-hidden="true" focusable="false" {...props}>
      <rect width="28" height="28" rx="7" fill="var(--color-text)" />
      <path
        d="M7 20.5c3.5 0 3.5-6 7-6s3.5-6 7-6"
        fill="none"
        stroke="var(--color-surface)"
        strokeWidth="2"
        strokeLinecap="round"
      />
      <circle cx="7" cy="20.5" r="2.25" fill="var(--color-surface)" />
      <circle
        cx="21"
        cy="8.5"
        r="2.25"
        fill="none"
        stroke="var(--color-surface)"
        strokeWidth="1.6"
      />
    </svg>
  );
}

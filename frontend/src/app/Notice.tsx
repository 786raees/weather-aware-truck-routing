import type { ReactNode, Ref } from 'react';
import styles from './Notice.module.css';

interface NoticeProps {
  readonly icon: ReactNode;
  readonly title: string;
  readonly children: ReactNode;
  readonly action?: ReactNode;
  /** `card` centres a blocking message in the map; `banner` floats a non-blocking one. */
  readonly variant?: 'card' | 'banner';
  readonly ref?: Ref<HTMLDivElement>;
}

/** A map-area message: no WebGL, basemap unavailable or the map chunk failing to load. */
export function Notice({ icon, title, children, action, variant = 'card', ref }: NoticeProps) {
  return (
    <div ref={ref} className={styles[variant]}>
      <div className={styles.box}>
        <span className={styles.icon}>{icon}</span>
        <div className={styles.text}>
          <p className={styles.title}>{title}</p>
          <p className={styles.body}>{children}</p>
          {action}
        </div>
      </div>
    </div>
  );
}

import { Mark } from './icons';
import styles from './Panel.module.css';

export const Brand = () => (
  <div className={styles.brand}>
    <Mark className={styles.mark} />
    <h1 className={styles.title}>Weather-Aware Truck Routing</h1>
  </div>
);

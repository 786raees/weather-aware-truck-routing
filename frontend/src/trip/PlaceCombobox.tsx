import { memo, useContext, useEffect, useId, useRef, useState, type ReactNode } from 'react';
import {
  Button,
  ComboBox,
  ComboBoxStateContext,
  Input,
  Label,
  ListBox,
  ListBoxItem,
  Popover,
  type Key,
} from 'react-aria-components';
import { limits } from '../api/limits';
import type { Place } from '../api/schemas';
import { usePlaces, type PlacesStatus } from '../api/usePlaces';
import { FieldMessage } from './FieldMessage';
import { Check } from './icons';
import { placeText, useTripForm, type PlaceFieldName } from './store';
import styles from './TripForm.module.css';

export const GEOCODER_DOWN = 'Place search is unavailable. Try again.';

const EMPTY: Record<PlacesStatus, string> = {
  short: `Type ${limits.place_query_min_chars} or more letters.`,
  loading: 'Searching…',
  error: 'Place search is unavailable.',
  success: 'No US places match.',
};

/** "Dallas" and "TX": the name first, the rest of the label as secondary text. */
function parts(place: Place): { primary: string; secondary: string } {
  const text = placeText(place);
  const prefix = `${place.name}, `;
  return text.startsWith(prefix)
    ? { primary: place.name, secondary: text.slice(prefix.length) }
    : { primary: text, secondary: '' };
}

/** Opens the list once a retried search has answered (it closed while search was down), so
 *  its suggestions, or "No US places match.", show. */
function OpenWhenReady({
  ready,
  onOpened,
}: {
  readonly ready: boolean;
  readonly onOpened: () => void;
}) {
  const state = useContext(ComboBoxStateContext);
  useEffect(() => {
    if (ready && state) {
      state.open();
      onOpened();
    }
  }, [ready, state, onOpened]);
  return null;
}

interface PlaceComboboxProps {
  readonly field: PlaceFieldName;
  readonly label: string;
  /** A form-level error for this field (same place). */
  readonly error?: string | null;
  /** Rendered at the end of the label's line (the swap button). */
  readonly action?: ReactNode;
}

/**
 * Origin or destination: a React Aria combobox over `/places` (FR-01). The field resolves only
 * when a suggestion is chosen; typing afterwards un-resolves it and the text is kept.
 */
export const PlaceCombobox = memo(function PlaceCombobox({
  field,
  label,
  error = null,
  action,
}: PlaceComboboxProps) {
  const { text, place } = useTripForm((state) => state[field]);
  const { results, status, retry } = usePlaces(text, place === null);
  // A chosen place stays the only item, so the collection always holds the selected key.
  const items = place ? [place] : results;
  const message = status === 'error' && !place ? GEOCODER_DOWN : error;
  const setText = useTripForm((state) => state.setText);
  const choose = useTripForm((state) => state.choose);
  const errorId = useId();
  const input = useRef<HTMLInputElement>(null);
  // Set when a retried search succeeds; cleared once the list is open, or when it fails.
  const [reopen, setReopen] = useState(false);

  const onSelectionChange = (key: Key | null) => {
    const chosen = items.find((item) => item.id === key);
    if (chosen) choose(field, chosen);
  };

  return (
    <div className={styles.field}>
      {/* Outside the ComboBox: a Button inside it would become the list's trigger button. */}
      {action && <div className={styles.labelAction}>{action}</div>}
      <ComboBox
        className={styles.combo}
        items={items}
        inputValue={text}
        onInputChange={(value) => setText(field, value)}
        selectedKey={place?.id ?? null}
        onSelectionChange={onSelectionChange}
        allowsCustomValue
        // While search is down the list closes; the error and Retry show under the field.
        allowsEmptyCollection={status !== 'error'}
        menuTrigger="input"
        isInvalid={message !== null}
        aria-describedby={message ? errorId : undefined}
      >
        <Label className={styles.label}>{label}</Label>
        <div className={`${styles.control} ${styles.comboControl}`} data-field-control>
          <Input
            ref={input}
            className={`${styles.input} ${styles.comboInput}`}
            placeholder="City or address"
            maxLength={limits.place_query_max_chars}
            spellCheck={false}
            autoComplete="off"
          />
          {place && !message && <Check className={styles.resolvedIcon} />}
        </div>
        <OpenWhenReady ready={reopen && status === 'success'} onOpened={() => setReopen(false)} />
        <Popover className={styles.popover} offset={4}>
          <ListBox<Place>
            className={styles.listbox}
            renderEmptyState={() => <p className={styles.empty}>{EMPTY[status]}</p>}
          >
            {(item) => {
              const { primary, secondary } = parts(item);
              return (
                // The option is named by its own (hidden) text, "Dallas, TX"; the two visible
                // spans show the same words without the comma, so no aria-label disagrees.
                <ListBoxItem id={item.id} textValue={placeText(item)} className={styles.option}>
                  <span className="visually-hidden">{placeText(item)}</span>
                  <span className={styles.optionName} aria-hidden="true">
                    {primary}
                  </span>
                  {secondary && (
                    <span className={styles.optionRegion} aria-hidden="true">
                      {secondary}
                    </span>
                  )}
                </ListBoxItem>
              );
            }}
          </ListBox>
        </Popover>
      </ComboBox>
      {message && (
        <div className={styles.messageRow}>
          <FieldMessage id={errorId} message={message} />
          {message === GEOCODER_DOWN && (
            <Button
              className={styles.inlineAction}
              onPress={() => {
                input.current?.focus(); // back to the text, which is kept
                void retry().then(setReopen);
              }}
            >
              Retry
            </Button>
          )}
        </div>
      )}
    </div>
  );
});

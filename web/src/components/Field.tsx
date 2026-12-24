import type { Key } from 'react';
import {
  Button as AriaButton,
  FieldError,
  Input,
  Label,
  ListBox,
  ListBoxItem,
  Popover,
  SearchField as AriaSearchField,
  Select,
  SelectValue,
  Text,
  TextField as AriaTextField,
  type TextFieldProps,
} from 'react-aria-components';
import styles from './Field.module.css';
import { Icon } from './Icon';

interface TextFieldOwnProps {
  label: string;
  hint?: string;
  /** A message from the server or from checks done on submit. */
  error?: string | null;
}

export function TextField({
  label,
  hint,
  error,
  ...props
}: TextFieldOwnProps & Omit<TextFieldProps, 'children' | 'className'>) {
  const invalid = Boolean(error) || props.isInvalid;
  return (
    <AriaTextField {...props} isInvalid={invalid} className={styles.field}>
      <Label className={styles.label}>{label}</Label>
      {hint && (
        <Text slot="description" className={styles.hint}>
          {hint}
        </Text>
      )}
      <Input className={styles.input} />
      <FieldError className={styles.error}>
        <Icon name="alert" size={18} />
        {error}
      </FieldError>
    </AriaTextField>
  );
}

export interface Choice<T extends string> {
  id: T;
  label: string;
}

interface SelectFieldProps<T extends string> {
  label: string;
  choices: readonly Choice<T>[];
  value: T | null;
  onChange: (value: T | null) => void;
  /** Shown when nothing is chosen, and offered as the first choice to clear it. */
  allLabel?: string;
  hideLabel?: boolean;
}

const ALL = '__all__';

export function SelectField<T extends string>({
  label,
  choices,
  value,
  onChange,
  allLabel,
  hideLabel,
}: SelectFieldProps<T>) {
  const items: Choice<string>[] = allLabel
    ? [{ id: ALL, label: allLabel }, ...choices]
    : [...choices];
  const selected: Key | null = value ?? (allLabel ? ALL : null);
  return (
    <Select
      className={styles.field}
      value={selected}
      onChange={(key) => {
        onChange(key === ALL || key === null ? null : (String(key) as T));
      }}
    >
      <Label className={hideLabel ? 'visually-hidden' : styles.label}>{label}</Label>
      <AriaButton className={styles.select}>
        <SelectValue />
        <Icon name="chevronDown" size={18} />
      </AriaButton>
      <Popover className={styles.popover}>
        <ListBox className={styles.listbox} items={items}>
          {(item) => (
            <ListBoxItem id={item.id} className={styles.option} textValue={item.label}>
              {item.label}
            </ListBoxItem>
          )}
        </ListBox>
      </Popover>
    </Select>
  );
}

interface SearchFieldProps {
  label: string;
  value: string;
  onChange: (value: string) => void;
  placeholder?: string;
}

export function SearchField({ label, value, onChange, placeholder }: SearchFieldProps) {
  return (
    <AriaSearchField
      value={value}
      onChange={onChange}
      className={`${styles.field} ${styles.search}`}
    >
      <Label className="visually-hidden">{label}</Label>
      <Icon name="reading" size={18} />
      <Input className={styles.input} placeholder={placeholder} />
      <AriaButton className={styles.clear} aria-label="Clear search">
        <Icon name="close" size={18} />
      </AriaButton>
    </AriaSearchField>
  );
}

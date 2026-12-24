import type { ReactNode } from 'react';
import { Dialog as AriaDialog, Heading, Modal, ModalOverlay } from 'react-aria-components';
import styles from './Dialog.module.css';

interface DialogProps {
  title: string;
  isOpen: boolean;
  onOpenChange: (open: boolean) => void;
  children: ReactNode;
  /** Only dismissible dialogs close when the backdrop is pressed. */
  dismissable?: boolean;
  role?: 'dialog' | 'alertdialog';
}

/**
 * A modal dialog. React Aria keeps focus inside while it is open and returns it
 * to the control that opened it when it closes.
 */
export function Dialog({
  title,
  isOpen,
  onOpenChange,
  children,
  dismissable = true,
  role = 'dialog',
}: DialogProps) {
  return (
    <ModalOverlay
      className={styles.overlay}
      isOpen={isOpen}
      onOpenChange={onOpenChange}
      isDismissable={dismissable}
    >
      <Modal className={styles.modal}>
        <AriaDialog className={styles.dialog} role={role}>
          <Heading slot="title">{title}</Heading>
          {children}
        </AriaDialog>
      </Modal>
    </ModalOverlay>
  );
}

export function DialogActions({ children }: { children: ReactNode }) {
  return <div className={styles.actions}>{children}</div>;
}

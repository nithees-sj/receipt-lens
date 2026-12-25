import { useRef, useState } from 'react';
import { Button as AriaButton, Menu, MenuItem, MenuTrigger, Popover } from 'react-aria-components';
import { useNavigate } from 'react-router';
import samples from '../fixtures/samples.json';
import { useMediaQuery } from '../hooks/useMediaQuery';
import { useUploads } from '../hooks/useUploads';
import { Button } from './Button';
import { Dialog, DialogActions } from './Dialog';
import { Icon } from './Icon';
import styles from './UploadMenu.module.css';

const TRY_PHOTOS = samples.samples.filter((sample) => sample.set === 'try');

function smallVersion(photo: string): string {
  return `/${photo.replace(/\.jpg$/, '-480.jpg')}`;
}

interface AddBillsMenuProps {
  className?: string;
}

/** Take a photo, choose photos, or use a sample photo. All three join the same upload queue. */
export function AddBillsMenu({ className }: AddBillsMenuProps) {
  const { addPhotos } = useUploads();
  const navigate = useNavigate();
  const camera = useRef<HTMLInputElement>(null);
  const files = useRef<HTMLInputElement>(null);
  const [picking, setPicking] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const touchScreen = useMediaQuery('(pointer: coarse)');

  const add = (list: FileList | null): void => {
    const photos = [...(list ?? [])];
    if (photos.length === 0) return;
    addPhotos(photos, 'upload');
    void navigate('/bills');
  };

  const readSample = async (photo: string, shopName: string): Promise<void> => {
    setProblem(null);
    try {
      const response = await fetch(`/${photo}`);
      if (!response.ok) throw new Error(String(response.status));
      const blob = await response.blob();
      addPhotos(
        [new File([blob], `Sample photo: ${shopName}`, { type: blob.type })],
        'sample_photo',
      );
      setPicking(false);
      void navigate('/bills');
    } catch {
      setProblem('We could not load that sample photo. Check your connection and try again.');
    }
  };

  return (
    <>
      <MenuTrigger>
        <AriaButton className={className ?? styles.trigger}>
          <Icon name="plus" />
          Add bills
        </AriaButton>
        <Popover placement="bottom end">
          <Menu
            className={styles.menu}
            onAction={(key) => {
              if (key === 'camera') camera.current?.click();
              if (key === 'files') files.current?.click();
              if (key === 'sample') setPicking(true);
            }}
          >
            {/* Rendered, not hidden with CSS, so a hidden item can never take the focus. */}
            {touchScreen && (
              <MenuItem id="camera" className={styles.item}>
                <Icon name="camera" />
                Take a photo
              </MenuItem>
            )}
            <MenuItem id="files" className={styles.item}>
              <Icon name="photos" />
              Choose photos
            </MenuItem>
            <MenuItem id="sample" className={styles.item}>
              <Icon name="receipt" />
              Use a sample photo
            </MenuItem>
          </Menu>
        </Popover>
      </MenuTrigger>
      <input
        ref={camera}
        type="file"
        accept="image/*"
        capture="environment"
        hidden
        onChange={(event) => {
          add(event.currentTarget.files);
          event.currentTarget.value = '';
        }}
      />
      <input
        ref={files}
        type="file"
        accept="image/*"
        multiple
        hidden
        onChange={(event) => {
          add(event.currentTarget.files);
          event.currentTarget.value = '';
        }}
      />
      <Dialog title="Use a sample photo" isOpen={picking} onOpenChange={setPicking}>
        <p className={styles.note}>
          These bills were drawn by code for shops that do not exist. Reading one uses one of your
          reads.
        </p>
        {problem && <p role="alert">{problem}</p>}
        <ul className={styles.samples}>
          {TRY_PHOTOS.map((sample) => (
            <li key={sample.sampleId}>
              <AriaButton
                className={styles.sample}
                onPress={() => {
                  void readSample(sample.photo, sample.shopName);
                }}
              >
                <img
                  src={smallVersion(sample.photo)}
                  alt=""
                  width={480}
                  height={640}
                  loading="lazy"
                />
                <span className={styles.sampleName}>{sample.shopName}</span>
              </AriaButton>
            </li>
          ))}
        </ul>
        <DialogActions>
          <Button
            variant="secondary"
            onPress={() => {
              setPicking(false);
            }}
          >
            Cancel
          </Button>
        </DialogActions>
      </Dialog>
    </>
  );
}

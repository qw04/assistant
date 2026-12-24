import { useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";

import { answer, api } from "../../shared/api/client.ts";
import { ApiFailure } from "../../shared/api/failure.ts";
import { AskFirst } from "../../shared/ask-first.tsx";
import { Button } from "../../shared/button.tsx";
import { Failure } from "../../shared/failure.tsx";
import { useSay } from "../../shared/messages.tsx";
import { useSave } from "../../shared/use-save.ts";
import entryStyles from "./entry.module.css";
import look from "./look.module.css";
import { usePhotoUploads } from "./photo-uploads.ts";
import styles from "./photos.module.css";
import { entriesKey, type Entry } from "./queries.ts";
import { useFocusAfterRemoval } from "./use-focus-after-removal.ts";

/**
 * An iPhone turns its photos into the first of these, because its own format (HEIC) isn't here.
 * Browsers other than Safari can't show that one.
 */
const ASKED_FOR = "image/jpeg,image/png,image/webp";

export function Photos({ entry: { id, images } }: { entry: Entry }) {
  const heading = useFocusAfterRemoval(images.length);
  const { uploads, add, tryAgain, forget } = usePhotoUploads(id);
  // The button that was pressed goes away, and would take the focus with it.
  const keepFocus = () => heading.current?.focus();
  return (
    <section className={entryStyles.part}>
      <h2 ref={heading} tabIndex={-1}>
        Photos
      </h2>
      {images.length > 0 && (
        <ul aria-label="Photos" className={styles.photos}>
          {images.map((image, at) => (
            <li key={image.id}>
              <Photo entryId={id} image={image} name={`Photo ${(at + 1).toString()}`} />
            </li>
          ))}
        </ul>
      )}
      {uploads.length > 0 && (
        <ul aria-label="Photos being added" className={styles.uploads}>
          {uploads.map(({ upload, failure }) => (
            <li key={upload.id}>
              <p>
                {failure === null
                  ? `Adding ${upload.file.name}…`
                  : `${upload.file.name} wasn’t added.`}
              </p>
              <Failure of={failure} />
              {failure !== null && (
                <div className={styles.buttons}>
                  {!isAboutTheFile(failure) && (
                    <Button
                      onClick={() => {
                        keepFocus();
                        tryAgain(upload);
                      }}
                    >
                      Try again
                    </Button>
                  )}
                  <Button
                    onClick={() => {
                      keepFocus();
                      forget(upload.id);
                    }}
                  >
                    Leave it out
                  </Button>
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
      <label className={styles.add}>
        <input
          type="file"
          accept={ASKED_FOR}
          multiple
          onChange={({ target }) => {
            add([...(target.files ?? [])]);
            target.value = ""; // so that the same file can be chosen again
          }}
        />
        Add photos
      </label>
    </section>
  );
}

/** The file is too big or isn't a photo, so sending it again can't work. */
function isAboutTheFile(failure: Error): boolean {
  return failure instanceof ApiFailure && [413, 415].includes(failure.status);
}

interface PhotoProps {
  entryId: string;
  image: Entry["images"][number];
  name: string;
}

function Photo({ entryId, image: { id, media_type }, name }: PhotoProps) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [cantBeShown, setCantBeShown] = useState(false);
  const [triedAgain, setTriedAgain] = useState(false);
  const address = `/entries/${entryId}/images/${id}`;
  const buttons = (
    <>
      <a
        href={address}
        download={`${name.toLowerCase().replace(" ", "-")}.${media_type.replace("image/", "")}`}
        className={look.plainLinkButton}
      >
        Download
      </a>
      <Remove entryId={entryId} imageId={id} />
    </>
  );
  if (cantBeShown) {
    return (
      <div className={styles.unshown}>
        <p>{name} can’t be shown here.</p>
        <div className={styles.buttons}>
          {media_type !== "image/heic" && (
            <Button
              onClick={() => {
                setCantBeShown(false);
                setTriedAgain(true);
              }}
            >
              Try again
            </Button>
          )}
          {buttons}
        </div>
      </div>
    );
  }
  return (
    <>
      <button
        type="button"
        className={styles.photo}
        aria-label={`Open ${name}`}
        autoFocus={triedAgain} // its button to try again had the focus
        onClick={() => dialog.current?.showModal()}
      >
        <img
          src={address}
          alt=""
          loading="lazy"
          onError={() => {
            setCantBeShown(true);
          }}
        />
      </button>
      <dialog ref={dialog} className={styles.opened} aria-label={name}>
        <div className={look.content}>
          <div className={styles.buttons}>
            <Button onClick={() => dialog.current?.close()}>Close</Button>
            {buttons}
          </div>
          <img src={address} alt={name} loading="lazy" />
        </div>
      </dialog>
    </>
  );
}

function Remove({ entryId, imageId }: { entryId: string; imageId: string }) {
  const queries = useQueryClient();
  const say = useSay();
  const removing = useSave(
    async () => {
      await answer(
        api.DELETE("/entries/{entry_id}/images/{image_id}", {
          params: { path: { entry_id: entryId, image_id: imageId } },
        }),
      );
      await queries.invalidateQueries({ queryKey: entriesKey });
    },
    () => {
      say("Photo removed");
    },
  );
  return (
    <AskFirst
      action="Remove"
      question="Remove this photo?"
      keep="Keep it"
      saving={removing}
      onConfirm={() => {
        removing.save(undefined);
      }}
    >
      It can’t be brought back.
    </AskFirst>
  );
}

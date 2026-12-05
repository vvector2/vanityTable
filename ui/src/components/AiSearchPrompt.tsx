import { useEffect, useState, type DragEvent } from "react";
import {
  chatSearch,
  MAX_CHAT_MESSAGES,
  MAX_MESSAGE_CHARS,
  type ChatCriteria,
  type ChatSearchResult,
} from "../api/chat";
import { errorMessage } from "../api/client";
import { createSearch, type NewSearch } from "../api/searches";
import { criteriaChips } from "../format";

// AI Search on Home (docs/feature/AiSearch.Feature.md): the user describes the search in
// their own words, answers follow-up questions until keywords and the maximum price are
// known, then adds one reference image and confirms.

// Image rules from docs/feature/AiSearch.Feature.md, section 5. The API checks them again
// from the file content; these checks only spare a useless upload.
const IMAGE_TYPES = ["image/jpeg", "image/png", "image/webp"];
const MAX_IMAGE_BYTES = 5 * 1024 * 1024;
const MAX_IMAGE_PX = 6000;

interface Turn {
  message: string;
  question: string | null;
}

// Keywords and the maximum price are required to create a search (section 3).
function toNewSearch(result: ChatSearchResult): NewSearch | null {
  const c: ChatCriteria = result.criteria;
  const keywords = (c.keywords ?? []).filter((word) => word.trim());
  if (result.status !== "Complete" || keywords.length === 0 || c.priceMax == null) return null;

  const criteria: NewSearch["criteria"] = { keywords, priceMax: c.priceMax };
  if (c.priceMin != null) criteria.priceMin = c.priceMin;
  if (c.excludeKeywords?.length) criteria.excludeKeywords = c.excludeKeywords;
  if (c.location?.city) criteria.location = c.location;
  if (c.description) criteria.description = c.description;
  return { title: (result.title || keywords.join(", ")).slice(0, 80), criteria };
}

function readDimensions(url: string): Promise<{ width: number; height: number }> {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.onload = () => resolve({ width: img.naturalWidth, height: img.naturalHeight });
    img.onerror = () => reject(new Error("unreadable image"));
    img.src = url;
  });
}

async function checkImage(file: File, url: string): Promise<string | null> {
  if (!IMAGE_TYPES.includes(file.type)) return "Dozwolone formaty: JPEG, PNG, WebP.";
  if (file.size > MAX_IMAGE_BYTES) return "Plik jest za duży (maks. 5 MB).";
  try {
    const { width, height } = await readDimensions(url);
    if (width > MAX_IMAGE_PX || height > MAX_IMAGE_PX) {
      return "Zdjęcie jest za duże (maks. 6000 × 6000 px).";
    }
  } catch {
    return "Nie udało się odczytać zdjęcia.";
  }
  return null;
}

function ImageDrop({
  image,
  previewUrl,
  error,
  disabled,
  onFile,
}: {
  image: File | null;
  previewUrl: string | null;
  error: string | null;
  disabled: boolean;
  onFile: (file: File) => void;
}) {
  const [dragging, setDragging] = useState(false);

  function onDrop(event: DragEvent<HTMLLabelElement>) {
    event.preventDefault();
    setDragging(false);
    const file = event.dataTransfer.files[0];
    if (file && !disabled) onFile(file);
  }

  return (
    <div className="image-drop-wrap">
      <label
        className={dragging ? "image-drop dragging" : "image-drop"}
        onDragOver={(event) => {
          event.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={onDrop}
      >
        <input
          type="file"
          className="visually-hidden"
          accept={IMAGE_TYPES.join(",")}
          disabled={disabled}
          onChange={(event) => {
            const file = event.target.files?.[0];
            if (file) onFile(file);
            event.target.value = "";
          }}
        />
        {previewUrl && image ? (
          <>
            <img className="image-drop-preview" src={previewUrl} alt="Wybrane zdjęcie" />
            <span className="image-drop-text">
              {image.name} · <u>zmień zdjęcie</u>
            </span>
          </>
        ) : (
          <span className="image-drop-text">
            <strong>Dodaj zdjęcie wzoru</strong>
            <span className="image-drop-desktop"> – przeciągnij je tutaj lub kliknij</span>
            <span className="image-drop-mobile"> – dotknij, aby wybrać</span>
            <br />
            JPEG, PNG lub WebP, do 5 MB
          </span>
        )}
      </label>
      {error && (
        <p className="search-prompt-error" role="alert">
          {error}
        </p>
      )}
    </div>
  );
}

export default function AiSearchPrompt({ onCreated }: { onCreated: () => void }) {
  const [turns, setTurns] = useState<Turn[]>([]);
  const [result, setResult] = useState<ChatSearchResult | null>(null);
  const [draft, setDraft] = useState("");
  const [asking, setAsking] = useState(false);
  const [chatError, setChatError] = useState<string | null>(null);

  const [image, setImage] = useState<File | null>(null);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [imageError, setImageError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);

  useEffect(() => () => {
    if (previewUrl) URL.revokeObjectURL(previewUrl);
  }, [previewUrl]);

  const newSearch = result ? toNewSearch(result) : null;
  const outOfMessages = !newSearch && turns.length >= MAX_CHAT_MESSAGES;
  const trimmed = draft.trim();
  const started = turns.length > 0;

  function reset() {
    setTurns([]);
    setResult(null);
    setDraft("");
    setChatError(null);
    setImage(null);
    setPreviewUrl(null);
    setImageError(null);
    setSaveError(null);
  }

  async function ask(event: { preventDefault(): void }) {
    event.preventDefault();
    if (!trimmed || asking) return;
    const messages = [...turns.map((turn) => turn.message), trimmed];
    setAsking(true);
    setChatError(null);
    try {
      const answer = await chatSearch(messages);
      const complete = toNewSearch(answer) !== null;
      setTurns([...turns, { message: trimmed, question: complete ? null : answer.question ?? null }]);
      setResult(answer);
      setDraft("");
    } catch (error: unknown) {
      setChatError(errorMessage(error));
    } finally {
      setAsking(false);
    }
  }

  async function pickImage(file: File) {
    const url = URL.createObjectURL(file);
    const problem = await checkImage(file, url);
    setSaveError(null);
    if (problem) {
      URL.revokeObjectURL(url);
      setImageError(problem);
      return;
    }
    setImageError(null);
    setImage(file);
    setPreviewUrl(url);
  }

  async function create() {
    if (!newSearch || !image) return;
    setSaving(true);
    setSaveError(null);
    try {
      await createSearch(newSearch, image);
      reset();
      onCreated();
    } catch (error: unknown) {
      setSaveError(errorMessage(error));
    } finally {
      setSaving(false);
    }
  }

  return (
    <section className="search-prompt">
      {started && (
        <ol className="chat" aria-live="polite">
          {turns.map((turn, index) => (
            <li key={index} className="chat-turn">
              <p className="chat-bubble chat-user">{turn.message}</p>
              {turn.question && <p className="chat-bubble chat-ai">{turn.question}</p>}
            </li>
          ))}
        </ol>
      )}

      {newSearch ? (
        <div className="criteria-summary card-surface">
          <h2>{newSearch.title}</h2>
          <div className="chips">
            {criteriaChips(newSearch.criteria).map((chip) => (
              <span key={chip} className="chip">
                {chip}
              </span>
            ))}
            {newSearch.criteria.excludeKeywords?.map((word) => (
              <span key={`-${word}`} className="chip chip-exclude">
                bez: {word}
              </span>
            ))}
          </div>
          {newSearch.criteria.description && (
            <p className="criteria-description">{newSearch.criteria.description}</p>
          )}
          <ImageDrop
            image={image}
            previewUrl={previewUrl}
            error={imageError}
            disabled={saving}
            onFile={pickImage}
          />
          {saveError && (
            <p className="search-prompt-error" role="alert">
              Nie udało się utworzyć wyszukiwania. {saveError}
            </p>
          )}
          <div className="search-prompt-actions">
            <button type="button" className="btn-reset secondary outline" disabled={saving} onClick={reset}>
              Zacznij od nowa
            </button>
            <button
              type="button"
              className="btn-search"
              disabled={!image || saving}
              aria-busy={saving}
              onClick={create}
            >
              Utwórz wyszukiwanie
            </button>
          </div>
        </div>
      ) : outOfMessages ? (
        <div className="search-prompt-row">
          <p className="search-prompt-hint">
            Nie udało się ustalić kryteriów w {MAX_CHAT_MESSAGES} wiadomościach. Spróbuj opisać
            wszystko w jednej.
          </p>
          <button type="button" className="btn-search" onClick={reset}>
            Zacznij od nowa
          </button>
        </div>
      ) : (
        <form className="search-prompt-form" onSubmit={ask}>
          <label htmlFor="search-prompt" className={started ? "visually-hidden" : undefined}>
            {started ? "Twoja odpowiedź" : "Czego szukasz?"}
          </label>
          <textarea
            id="search-prompt"
            rows={started ? 3 : 5}
            maxLength={MAX_MESSAGE_CHARS}
            value={draft}
            disabled={asking}
            onChange={(event) => setDraft(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) ask(event);
            }}
            placeholder={
              started
                ? "Odpowiedz na pytanie"
                : "Np. retro toaletka z lustrem, jasne drewno, do 600 zł, Warszawa i okolice"
            }
          />
          {chatError && (
            <p className="search-prompt-error" role="alert">
              {chatError}
            </p>
          )}
          <div className="search-prompt-row">
            <p className="search-prompt-hint">
              {started ? (
                <>
                  Wiadomość {turns.length + 1} z {MAX_CHAT_MESSAGES}.{" "}
                  <button type="button" className="link-button" onClick={reset} disabled={asking}>
                    Zacznij od nowa
                  </button>
                </>
              ) : (
                "Opisz własnymi słowami, co, w jakiej cenie i gdzie. Jeśli czegoś zabraknie, dopytam."
              )}
            </p>
            <button type="submit" className="btn-search" disabled={!trimmed || asking} aria-busy={asking}>
              {started ? "Odpowiedz" : "Szukaj"}
            </button>
          </div>
        </form>
      )}
    </section>
  );
}

import type { ReactNode } from 'react';
import type { Shell, View } from '../view';
import { Stack } from './parts';
import './lexikon.css';

interface Card {
  lang: string;
  language: string;
  /** Background, chosen as languageTone() of the web client does. */
  tone: 1 | 2 | 3 | 4;
  word: string;
  long?: boolean;
  grammar: string;
  sentence: ReactNode;
  translation: string;
}

const CARDS: Record<View['kind'], Card> = {
  login: {
    lang: 'de',
    language: 'German',
    tone: 3,
    word: 'Schlüssel',
    grammar: 'noun, masculine',
    sentence: (
      <>
        Der <mark>Schlüssel</mark> steckt schon in der Tür.
      </>
    ),
    translation: 'key',
  },
  register: {
    lang: 'fr',
    language: 'French',
    tone: 2,
    word: 'bienvenue',
    long: true,
    grammar: 'noun, feminine',
    sentence: (
      <>
        Je vous souhaite la <mark>bienvenue</mark>.
      </>
    ),
    translation: 'welcome',
  },
  otp: {
    lang: 'es',
    language: 'Spanish',
    tone: 4,
    word: 'segundo',
    grammar: 'noun, masculine',
    sentence: (
      <>
        Espera un <mark>segundo</mark>, ya voy.
      </>
    ),
    translation: 'second',
  },
  reset: {
    lang: 'it',
    language: 'Italian',
    tone: 1,
    word: 'dimenticare',
    long: true,
    grammar: 'verb',
    sentence: (
      <>
        È facile <mark>dimenticare</mark> una parola.
      </>
    ),
    translation: 'to forget',
  },
  info: {
    lang: 'fr',
    language: 'French',
    tone: 2,
    word: 'lettre',
    grammar: 'noun, feminine',
    sentence: (
      <>
        La <mark>lettre</mark> est arrivée ce matin.
      </>
    ),
    translation: 'letter',
  },
};

const Lexikon: Shell = ({ view }) => {
  const card = CARDS[view.kind];
  return (
    <div className="screen t-lexikon" data-kind={view.kind}>
      <header className="l-top">
        <span className="l-brand">Lexikon</span>
      </header>
      <div className="l-body">
        <aside className="l-card" data-tone={card.tone} aria-label="Flashcard">
          <p className="l-tag">{card.language}</p>
          <p className="l-word" lang={card.lang} data-long={card.long}>
            {card.word}
          </p>
          <p className="l-gram">{card.grammar}</p>
          <p className="l-sent" lang={card.lang}>
            {card.sentence}
          </p>
          <p className="l-tr">{card.translation}</p>
        </aside>
        <main className="l-panel">
          <Stack view={view} prefix="l" title={view.title} />
        </main>
      </div>
    </div>
  );
};

export default Lexikon;

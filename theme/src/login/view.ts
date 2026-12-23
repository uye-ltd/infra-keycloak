import type { ComponentProps, ReactNode } from 'react';

/** What a page consists of. The three shells arrange the same parts, each in its own way. */
export interface View {
  /** Picks the flashcard in Lexikon and small layout differences. */
  kind: 'login' | 'register' | 'otp' | 'reset' | 'info';
  title: string;
  lead?: ReactNode;
  /** Paragraphs of a page that only says something. */
  notes?: ReactNode[];
  /** Name of the main panel in uyepress. */
  tab: string;
  form?: FormView;
  /** Other ways to go on, below the form or beside it. */
  others?: { tab?: string; text?: string; divider?: boolean; items: ReactNode[] };
  foot?: ReactNode;
  /** Which messages of Keycloak the page shows; "errors" where its own text says the rest. */
  messages?: 'all' | 'errors' | 'none';
}

export interface FormView extends Pick<ComponentProps<'form'>, 'id' | 'action' | 'onSubmit'> {
  fields?: ReactNode;
  /** A checkbox in the last row of the form. */
  option?: ReactNode;
  /** A link beside the checkbox or the button. */
  link?: ReactNode;
  submit: ReactNode;
  cancel?: ReactNode;
}

/** The view with the parts that are the same on every page filled in; see Screen.tsx. */
export interface FullView extends View {
  status?: { type: 'success' | 'warning' | 'error' | 'info'; html: string };
  who?: { name: string; restart: ReactNode };
}

export type Shell = (props: { view: FullView }) => ReactNode;

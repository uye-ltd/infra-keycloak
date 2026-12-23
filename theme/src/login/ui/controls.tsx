import { type ComponentProps, type ReactNode, useEffect, useRef, useState } from 'react';
import { kcSanitize } from 'keycloakify/lib/kcSanitize';
import { usePage } from '../page';
import { EyeIcon } from './icons';

/** Text from Keycloak: it may contain markup, so it goes through Keycloakify's sanitiser. */
export function Html({ html, ...rest }: { html: string } & ComponentProps<'span'>) {
  return <span {...rest} dangerouslySetInnerHTML={{ __html: kcSanitize(html) }} />;
}

/** Underscores between words, the spelling of UYE. They stay spaces for readers and searches. */
export function Snake({ children }: { children: string }) {
  return children.split(' ').map((word, i, words) => (
    <span key={i} className="word">
      {word}
      {i < words.length - 1 && <span className="us"> </span>}
    </span>
  ));
}

type ButtonProps = { kind?: 'p' | 's'; icon?: ReactNode } & ComponentProps<'button'>;

export function Button({ kind = 'p', icon, children, className = '', ...rest }: ButtonProps) {
  const { theme } = usePage();
  const snake = theme === 'uye' && kind === 'p' && typeof children === 'string';
  return (
    <button className={`btn ${kind} ${className}`} {...rest}>
      {icon}
      <span>{snake ? <Snake>{children}</Snake> : children}</span>
    </button>
  );
}

export function ButtonLink({
  icon,
  children,
  className = '',
  ...rest
}: ComponentProps<'a'> & { icon?: ReactNode }) {
  return (
    <a className={`btn s ${className}`} {...rest}>
      {icon}
      <span>{children}</span>
    </a>
  );
}

export const Link = ({ className = '', ...rest }: ComponentProps<'a'>) => (
  <a className={`link ${className}`} {...rest} />
);

/** A form that is sent once: a second click must not repeat a step that Keycloak has finished. */
export function PostForm({ onSubmit, ...rest }: ComponentProps<'form'>) {
  const sent = useRef(false);
  useEffect(() => {
    const reset = () => {
      sent.current = false;
    };
    addEventListener('pageshow', reset);
    return () => {
      removeEventListener('pageshow', reset);
    };
  }, []);
  return (
    <form
      method="post"
      onSubmit={(event) => {
        if (sent.current) {
          event.preventDefault();
          return;
        }
        onSubmit?.(event);
        sent.current = !event.defaultPrevented;
      }}
      {...rest}
    />
  );
}

type FieldProps = {
  id: string;
  label: ReactNode;
  hint?: string;
  /** Message of Keycloak for this field. */
  error?: string;
  /** Marks the field although the message stands elsewhere. */
  invalid?: boolean;
} & ComponentProps<'input'>;

export function Field({ id, label, hint, error, invalid, type = 'text', ...rest }: FieldProps) {
  const { theme, t } = usePage();
  const [shown, setShown] = useState(false);
  const secret = type === 'password';
  const input = (
    <input
      className="in"
      id={id}
      name={id}
      type={secret && shown ? 'text' : type}
      aria-invalid={invalid || error ? true : undefined}
      aria-describedby={
        [hint && `${id}-hint`, error && `${id}-error`].filter(Boolean).join(' ') || undefined
      }
      {...(type === 'email' && { inputMode: 'email' })}
      autoCapitalize="none"
      spellCheck={false}
      {...rest}
    />
  );
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      {secret ? (
        <div className="pw">
          {input}
          <button
            type="button"
            className="eye"
            aria-label={t(shown ? 'hidePassword' : 'showPassword')}
            aria-controls={id}
            onClick={() => {
              setShown(!shown);
            }}
          >
            {theme === 'uye' ? t(shown ? 'hide' : 'show') : <EyeIcon off={shown} />}
          </button>
        </div>
      ) : (
        input
      )}
      {hint && (
        <p className="hint" id={`${id}-hint`}>
          {hint}
        </p>
      )}
      {error && (
        <p className="err" id={`${id}-error`} role="alert">
          <Html html={error} />
        </p>
      )}
    </div>
  );
}

export function Check({ label, ...rest }: { label: ReactNode } & ComponentProps<'input'>) {
  return (
    <label className="check">
      <input type="checkbox" {...rest} />
      <span>{label}</span>
    </label>
  );
}

/** Keycloak's own fields that the page fills in or passes back unchanged. */
export const Hidden = ({ values }: { values: Record<string, string | undefined> }) =>
  Object.entries(values).map(([name, value]) => (
    <input key={name} type="hidden" id={name} name={name} defaultValue={value} />
  ));

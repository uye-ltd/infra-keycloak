import type { ReactNode } from 'react';
import { usePage } from '../page';
import { Button, Html, PostForm } from '../ui/controls';
import type { FormView, FullView } from '../view';

export const Status = ({ status }: { status: NonNullable<FullView['status']> }) => (
  <p className={`status ${status.type}`} role={status.type === 'error' ? 'alert' : 'status'}>
    <Html html={status.html} />
  </p>
);

export function Who({ name }: { name: string }) {
  const { t } = usePage();
  return (
    <>
      {t('signedInAs')} <b>{name}</b>
    </>
  );
}

export const Paragraphs = ({ items, className }: { items: ReactNode[]; className?: string }) =>
  items.map((item, i) => (
    <p key={i} className={className}>
      {item}
    </p>
  ));

/** The form as uye and Lexikon show it: fields, one row of small things, a wide button. */
export function StackedForm({ form }: { form: FormView }) {
  const { fields, option, link, submit, cancel, ...rest } = form;
  return (
    <PostForm {...rest}>
      {fields}
      {(option ?? link) && (
        <div className="row">
          {option}
          {link}
        </div>
      )}
      <Button>{submit}</Button>
      {cancel}
    </PostForm>
  );
}

/** Title to footer, the same order in uye (prefix u) and Lexikon (prefix l). */
export function Stack({
  view,
  prefix,
  title,
}: {
  view: FullView;
  prefix: string;
  title: ReactNode;
}) {
  const { t } = usePage();
  const { lead, status, who, notes, form, others, foot } = view;
  return (
    <>
      <h1>{title}</h1>
      {lead && <p className={`${prefix}-lead`}>{lead}</p>}
      {who && (
        <p className={`${prefix}-who`}>
          <Who name={who.name} />
        </p>
      )}
      {status && <Status status={status} />}
      {notes && <Paragraphs items={notes} className={`${prefix}-lead`} />}
      {form && <StackedForm form={form} />}
      {others && (
        <div className={`${prefix}-alt`}>
          {others.divider && <p className="or">{t('or')}</p>}
          {others.items}
        </div>
      )}
      {foot && <p className={`${prefix}-foot`}>{foot}</p>}
      {who && <p className={`${prefix}-foot`}>{who.restart}</p>}
    </>
  );
}

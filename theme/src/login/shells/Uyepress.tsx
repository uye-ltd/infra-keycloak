import type { ReactNode } from 'react';
import { Button, PostForm } from '../ui/controls';
import type { Shell } from '../view';
import { Paragraphs, Status, Who } from './parts';
import './uyepress.css';

/** The mark of uyepress as a record sleeve: two shifted letters, black where they overlap. */
const Sleeve = () => (
  <div className="p-sleeve" aria-hidden>
    <svg className="p-cover" viewBox="0 0 64 64">
      <defs>
        <mask id="over" maskUnits="userSpaceOnUse" x="0" y="0" width="64" height="64">
          <path d="M14 7v24a14 14 0 0 0 28 0V7" fill="none" strokeWidth="14" stroke="#fff" />
        </mask>
      </defs>
      <rect width="64" height="64" fill="#f2c230" />
      <g transform="rotate(-8 32 32)" fill="none" strokeWidth="14">
        <path d="M14 7v24a14 14 0 0 0 28 0V7" stroke="#fbfaf6" />
        <path d="M22 13v24a14 14 0 0 0 28 0V13" stroke="#1f3fae" />
        <g mask="url(#over)">
          <path d="M22 13v24a14 14 0 0 0 28 0V13" stroke="#111" />
        </g>
      </g>
    </svg>
    <svg className="p-disc" viewBox="0 0 130 130">
      <circle cx="65" cy="65" r="63" fill="#2b2b2b" stroke="#555" />
      <g fill="none" stroke="#555">
        <circle cx="65" cy="65" r="52" />
        <circle cx="65" cy="65" r="42" />
        <circle cx="65" cy="65" r="32" />
      </g>
      <circle cx="65" cy="65" r="22" fill="#f2c230" />
      <circle cx="65" cy="65" r="3" fill="#111" />
    </svg>
  </div>
);

const Section = ({ tab, children }: { tab: string; children: ReactNode }) => (
  <section className="p-sec">
    <h2 className="tab">{tab}</h2>
    <div className="p-panel">{children}</div>
  </section>
);

const Uyepress: Shell = ({ view }) => {
  const { title, lead, tab, status, who, notes, form, others, foot } = view;
  // Other methods get a panel of their own; a page that only says something keeps its button inside.
  const beside = others?.tab ? others : undefined;
  const inside = others?.tab ? undefined : others;
  const { fields, option, submit, cancel, link, ...attributes } = form ?? { submit: undefined };
  const links = (
    <>
      {link}
      {foot}
      {who?.restart}
    </>
  );
  return (
    <div className="screen t-uyepress">
      <header className="p-top">
        <span className="p-brand">uyepress</span>
      </header>
      <main className="p-body">
        <div className="p-spine">
          <Sleeve />
          <div className="p-title">
            <h1>{title}</h1>
            {lead && <p className="p-lead">{lead}</p>}
          </div>
        </div>
        <div className="p-cols" data-one={beside ? undefined : true}>
          <Section tab={tab}>
            {who && (
              <p className="p-who">
                <Who name={who.name} />
              </p>
            )}
            {status && <Status status={status} />}
            {notes && <Paragraphs items={notes} />}
            {form ? (
              <PostForm {...attributes}>
                {fields}
                {option}
                <div className="p-act">
                  {links}
                  {cancel}
                  <Button>{submit}</Button>
                </div>
              </PostForm>
            ) : (
              <>
                {who && <div className="p-stack">{inside?.items}</div>}
                <div className={foot || who ? 'p-act' : 'p-stack'}>
                  {links}
                  {!who && inside?.items}
                </div>
              </>
            )}
          </Section>
          {beside?.tab && (
            <Section tab={beside.tab}>
              {beside.text && <p>{beside.text}</p>}
              {beside.items}
            </Section>
          )}
        </div>
      </main>
    </div>
  );
};

export default Uyepress;

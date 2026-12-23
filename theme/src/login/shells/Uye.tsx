import { Snake } from '../ui/controls';
import type { Shell } from '../view';
import { Stack } from './parts';
import './uye.css';

const Uye: Shell = ({ view }) => (
  <div className="screen t-uye">
    <div className="u-art" aria-hidden>
      <div className="u-scene">
        <div className="u-cover u-deep" />
        <div className="u-cover u-mid" />
        <div className="u-cover u-front" />
        <ul className="u-logo">
          <li className="m">Beauty.</li>
          <li className="m">Audacity.</li>
          <li className="m">Luck.</li>
          <li>&gt;UYE.</li>
        </ul>
      </div>
    </div>
    <main className="u-main">
      <Stack view={view} prefix="u" title={<Snake>{view.title}</Snake>} />
    </main>
  </div>
);

export default Uye;

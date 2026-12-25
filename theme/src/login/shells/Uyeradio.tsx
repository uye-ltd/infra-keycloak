import type { Shell } from '../view';
import { Stack } from './parts';
import './uyeradio.css';

const Uyeradio: Shell = ({ view }) => (
  <div className="screen t-uyeradio" data-kind={view.kind}>
    <main className="r-page">
      <Stack view={view} prefix="r" title={view.title} />
    </main>
  </div>
);

export default Uyeradio;

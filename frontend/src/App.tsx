import { useEffect, useState, type ReactNode } from 'react';
import { useRoute } from './router';
import { Band, BandSlotProvider } from './ui/Band';
import { IconSprite } from './ui/Icons';
import DashboardPage from './pages/DashboardPage';
import RunsPage from './pages/RunsPage';
import NewRunPage from './pages/NewRunPage';
import ViewerPage from './pages/ViewerPage';
import ComparePage from './pages/ComparePage';
import ReportPage from './pages/ReportPage';
import ComparisonReportPage from './pages/ComparisonReportPage';

const TITLES = { dashboard: 'Dashboard', runs: 'Runs', new: 'New run', run: 'Viewer', compare: 'Compare runs', report: 'Run report', compareReport: 'Comparison report' } as const;

/** The app shell: the dark top bar and one screen, chosen by the URL hash. */
export default function App() {
  const route = useRoute();
  const [extra, setExtra] = useState<ReactNode>(null);
  useEffect(() => {
    document.title = `${TITLES[route.name]} · PreWorks`;
  }, [route.name]);
  let page: ReactNode;
  switch (route.name) {
    case 'dashboard':
      page = <DashboardPage />;
      break;
    case 'runs':
      page = <RunsPage />;
      break;
    case 'new':
      page = <NewRunPage key={route.from ?? 'blank'} from={route.from} />;
      break;
    case 'run':
      page = <ViewerPage key={route.id} runId={route.id} />;
      break;
    case 'report':
      page = <ReportPage key={route.id} runId={route.id} />;
      break;
    case 'compare':
      page = <ComparePage initial={route.runs} />;
      break;
    case 'compareReport':
      page = <ComparisonReportPage key={route.runs.join(',')} runIds={route.runs} />;
      break;
  }
  return (
    <BandSlotProvider value={setExtra}>
      <div className="app">
        <IconSprite />
        <Band route={route} extra={extra} />
        <main>{page}</main>
      </div>
    </BandSlotProvider>
  );
}

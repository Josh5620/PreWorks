/** Placeholder until this screen is built in its own step. */
export default function ViewerPage({ runId }: { runId: string }) {
  return <div className="page"><p className="subtle">This screen is being rebuilt ({String(runId)}).</p></div>;
}

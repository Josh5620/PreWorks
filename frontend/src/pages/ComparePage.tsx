/** Placeholder until this screen is built in its own step. */
export default function ComparePage({ initial }: { initial: string[] }) {
  return <div className="page"><p className="subtle">This screen is being rebuilt ({String(initial.join(', '))}).</p></div>;
}

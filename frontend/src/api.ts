export interface Health {
  status: string;
  version: string;
  sim_model: string | null;
  openrouter_key_set: boolean;
  gemini_key_set: boolean;
}

export async function fetchHealth(): Promise<Health> {
  const response = await fetch('/api/health');
  if (!response.ok) {
    throw new Error(`Backend returned ${response.status}`);
  }
  return response.json();
}

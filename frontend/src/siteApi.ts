export type Service = { service_id: string; name: string; description: string; category: string };
export type Branch = { branch_id: string; name: string; address: string; phone: string | null; working_hours: { day_of_week: number; closed: boolean; open_time: string | null; close_time: string | null }[] };
export type Catalog = { as_of: string; synthetic: boolean; services: Service[]; branches: Branch[]; prices: { price_id: string; service_id: string; branch_id: string; price: number; currency: string; effective_from: string; effective_to: string | null }[]; faq: { id: string; question: string; answer: string }[]; warnings: string[] };
export async function loadCatalog(signal: AbortSignal): Promise<Catalog> {
  const r = await fetch('/api/v1/public/catalog', { signal, cache: 'no-store' });
  if (!r.ok) throw new Error('Chưa tải được thông tin đã duyệt. Bạn vui lòng thử lại.');
  return r.json() as Promise<Catalog>;
}

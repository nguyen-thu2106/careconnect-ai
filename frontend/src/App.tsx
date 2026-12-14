import { useEffect, useRef, useState } from 'react';
import ChatWidget from './ChatWidget';
import EmployeeDashboard from './EmployeeDashboard';
import KnowledgeDashboard from './KnowledgeDashboard';
import AdminDashboard from './AdminDashboard';
import type { ChatHandle } from './ChatWidget';
import { loadCatalog } from './siteApi';
import type { Catalog } from './siteApi';
import './App.css';

const pages = [['home', 'Trang chủ'], ['services', 'Dịch vụ'], ['pricing', 'Bảng giá'], ['about', 'Giới thiệu'], ['contact', 'Liên hệ'], ['faq', 'Hỏi đáp']] as const;
type Page = typeof pages[number][0];
function route(): Page { const path = location.hash.replace(/^#\/?/, '') || 'home';return pages.some(([key]) => key === path) ? path as Page : 'home'; }
const money = (n: number) => new Intl.NumberFormat('vi-VN', { style: 'currency', currency: 'VND', maximumFractionDigits: 0 }).format(n);
const date = (s: string) => s.split('-').reverse().join('/');
function ClinicIllustration() {
  return <svg className="clinic-illustration" viewBox="0 0 560 450" role="img" aria-label="Minh họa không gian tiếp nhận CareConnect giả lập">
    <defs><linearGradient id="wall" x2="1" y2="1"><stop stopColor="#e7eee6" /><stop offset="1" stopColor="#b9cec2" /></linearGradient><linearGradient id="glass" x2="1" y2="1"><stop stopColor="#e9f3ed" /><stop offset="1" stopColor="#abcac4" /></linearGradient></defs>
    <rect x="20" y="25" width="520" height="400" rx="160" fill="#e3ece5" /><path d="M40 333L260 200 535 335 310 445z" fill="#d5dfd5" />
    <path d="M104 283V118l175-77 181 92v165L279 212z" fill="url(#wall)" /><path d="M279 41v171l181 86V133z" fill="#adc8bc" />
    <path d="M132 144l114-50v122l-114 51z" fill="url(#glass)" /><path d="M184 122v123M132 202l114-51" stroke="#fafcf9" strokeWidth="6" />
    <path d="M320 111l90 44v100l-90-43z" fill="#f3f5ec" /><path d="M365 152v34m-16-25l32 16" stroke="#27817a" strokeWidth="9" />
    <path d="M185 290l133-61 98 47-133 65z" fill="#faf9ee" /><path d="M185 290v55l98 49v-53z" fill="#d6d8c7" /><path d="M283 341v53l133-66v-52z" fill="#f0ecdc" />
    <path d="M250 275l43-20 29 14-43 21z" fill="#317d73" /><path d="M261 262v-35l43 21v36z" fill="#245e58" />
    <path d="M110 331v-66m0 21c-36-10-36-41-29-57 26 8 35 27 29 57m2 15c35-14 38-43 29-60-24 11-33 32-29 60" stroke="#3b7763" fill="#5b9273" strokeWidth="3" /><path d="M90 327h41l-7 40H97z" fill="#c89b78" />
    <ellipse cx="453" cy="349" rx="31" ry="15" fill="#b7cdc1" /><path d="M444 336v-66m0 15c-28-6-30-28-24-43 22 6 29 24 24 43m2 22c26-9 30-29 23-45-19 8-26 24-23 45" stroke="#396b57" fill="#72a380" strokeWidth="3" /><path d="M431 333h30l-5 31h-20z" fill="#ead7b8" />
    <path d="M168 372l35-18 35 17-35 18z" fill="#39847b" /><path d="M175 364v-30l35-17v30z" fill="#80aba0" /><path d="M175 372v20m54-22v20" stroke="#597b6f" strokeWidth="4" />
  </svg>;
}
function ClinicWebsite() {
  const [page, setPage] = useState<Page>(route), [menu, setMenu] = useState(false);
  const [loaded, setLoaded] = useState<{ key: string; value: Catalog | null; error: string }>({ key: '', value: null, error: '' }), [retry, setRetry] = useState(0);
  const [branch, setBranch] = useState(''), [search, setSearch] = useState('');
  const main = useRef<HTMLElement>(null), first = useRef(true), widget = useRef<ChatHandle>(null);
  const chat = (text?: string) => widget.current?.open(text);
  const key = `${page}:${retry}`, catalog = loaded.key === key ? loaded.value : null, error = loaded.key === key ? loaded.error : '';
  useEffect(() => { const changed = () => { setPage(route());setRetry(n => n + 1);setMenu(false); };window.addEventListener('hashchange', changed);return () => window.removeEventListener('hashchange', changed); }, []);
  useEffect(() => { if (first.current) { first.current = false;return; }window.scrollTo({ top: 0, behavior: 'instant' });main.current?.focus({ preventScroll: true }); }, [page]);
  useEffect(() => {
    const controller = new AbortController();let stopped = false;const timeout = setTimeout(() => controller.abort(), 12000);
    loadCatalog(controller.signal).then(value => { if (!stopped) setLoaded({ key, value, error: '' }); }).catch(() => { if (!stopped) setLoaded({ key, value: null, error: 'Thông tin hiện chưa tải được. Bạn vui lòng thử lại sau.' }); }).finally(() => clearTimeout(timeout));
    return () => { stopped = true;clearTimeout(timeout);controller.abort(); };
  }, [key]);
  useEffect(() => { const refresh = () => { if (document.visibilityState === 'visible') setRetry(n => n + 1); };document.addEventListener('visibilitychange', refresh);window.addEventListener('online', refresh);return () => { document.removeEventListener('visibilitychange', refresh);window.removeEventListener('online', refresh); }; }, []);
  const status = !catalog && <div className="data-status" role={error ? 'alert' : 'status'}>{error || 'Đang tải thông tin đã được công bố…'}{error && <button onClick={() => setRetry(n => n + 1)}>Thử lại</button>}</div>;
  const services = catalog?.services.filter(s => `${s.name} ${s.description}`.toLocaleLowerCase('vi').includes(search.toLocaleLowerCase('vi'))) ?? [];
  const titles: Record<Page, [string, string]> = { home: ['', ''], services: ['DỊCH VỤ', 'Tìm dịch vụ phù hợp với nhu cầu.'], pricing: ['BẢNG GIÁ', 'Rõ thông tin. Chủ động lựa chọn.'], about: ['VỀ CARECONNECT', 'Bắt đầu bằng việc lắng nghe.'], contact: ['LIÊN HỆ', 'Kết nối với chi nhánh của bạn.'], faq: ['HỎI ĐÁP', 'Những điều bạn muốn biết.'] };
  return <>
    <a className="skip-link" href="#main-content" onClick={e => { e.preventDefault();main.current?.focus(); }}>Bỏ qua điều hướng</a>
    <div className="demo-strip">CareConnect Clinic · Phòng khám và thông tin hoàn toàn giả lập</div>
    <header className="site-header"><a className="brand" href="#/home" aria-label="CareConnect trang chủ"><span className="brand-mark" aria-hidden="true">+</span><span>CareConnect<small>CLINIC</small></span></a><button className="menu-toggle" onClick={() => setMenu(!menu)} aria-label="Mở điều hướng" aria-expanded={menu}>☰</button><nav aria-label="Điều hướng chính" className={menu ? 'expanded' : ''}>{pages.map(([key, label]) => <a key={key} href={`#/${key}`} aria-current={page === key ? 'page' : undefined}>{label}</a>)}</nav><button className="button header-chat" onClick={() => chat()}>Hỏi CareConnect <span aria-hidden="true">↗</span></button></header>
    <main id="main-content" ref={main} tabIndex={-1} className="site-main">
      {page === 'home' ? <>
        <section className="hero"><div className="hero-copy"><p className="eyebrow"><span /> THÔNG TIN RÕ RÀNG · KẾT NỐI DỄ DÀNG</p><h1>Tìm hiểu dịch vụ.<br /><em>Chia sẻ nhu cầu<br className="desktop-break" /> của bạn.</em></h1><p className="lead">Khám phá danh mục dịch vụ, tham khảo bảng giá theo chi nhánh và trao đổi với CareConnect ngay trên website.</p><div className="hero-actions"><a className="button" href="#/services">Khám phá dịch vụ <span aria-hidden="true">↗</span></a><button className="text-button" onClick={() => chat()}>Trò chuyện cùng chúng tôi <span aria-hidden="true">→</span></button></div><div className="hero-facts"><span><b>{catalog ? catalog.services.length : '—'}</b> dịch vụ trong danh mục</span><span><b>{catalog ? catalog.branches.length : '—'}</b> chi nhánh giả lập</span></div></div><div className="hero-art"><span className="art-caption">MỘT KHÔNG GIAN ĐỂ BẮT ĐẦU</span><ClinicIllustration /><div className="art-note"><span aria-hidden="true">✦</span><div>CareConnect lắng nghe<small>Hỏi thông tin hoặc chia sẻ phản hồi</small></div></div><small className="illustration-note">Minh họa không gian giả lập</small></div></section>
        <section className="pathways" aria-label="Bạn cần hỗ trợ gì?"><a href="#/pricing"><span>01</span><div><h2>Tham khảo bảng giá</h2><p>Theo đúng dịch vụ và chi nhánh.</p></div><b aria-hidden="true">↗</b></a><a href="#/contact"><span>02</span><div><h2>Tìm chi nhánh</h2><p>Địa chỉ và giờ hoạt động đã công bố.</p></div><b aria-hidden="true">↗</b></a><button onClick={() => chat()}><span>03</span><div><h2>Chia sẻ với CareConnect</h2><p>Đặt câu hỏi hoặc gửi ý kiến của bạn.</p></div><b aria-hidden="true">↗</b></button></section>
        <section className="page-section"><div className="section-heading"><div><p className="eyebrow">DANH MỤC DỊCH VỤ</p><h2>Thông tin để bạn bắt đầu.</h2></div><a className="text-button" href="#/services">Xem tất cả dịch vụ →</a></div>{status}<div className="service-grid">{catalog?.services.slice(0, 3).map((s, i) => <article className="service-card" key={s.service_id}><span className="service-symbol" aria-hidden="true">{['✦', '◇', '⊕'][i]}</span><p className="card-kicker">DỊCH VỤ {String(i + 1).padStart(2, '0')}</p><h3>{s.name}</h3><p>{s.description}</p><button className="text-button" onClick={() => chat(`Tôi muốn biết thêm về dịch vụ ${s.name}.`)}>Hỏi thêm về dịch vụ ↗</button></article>)}</div></section>
      </> : <>
        <section className="page-intro"><p className="eyebrow">{titles[page][0]}</p><h1>{titles[page][1]}</h1><p>Thông tin trong môi trường giả lập CareConnect Clinic, chỉ dùng phát triển và đánh giá phần mềm.</p></section>
        {page === 'services' && <section className="page-section"><label className="search-field">Tìm dịch vụ<input value={search} onChange={e => setSearch(e.target.value)} placeholder="Nhập tên dịch vụ…" /></label>{status}{catalog && !services.length && <p className="data-status">Không tìm thấy dịch vụ phù hợp. Bạn có thể đổi từ khóa hoặc hỏi qua chat.</p>}<div className="service-grid">{services.map((s, i) => <article className="service-card" key={s.service_id}><span className="service-symbol" aria-hidden="true">{['✦', '◇', '⊕'][i % 3]}</span><h2>{s.name}</h2><p>{s.description}</p><div className="card-actions"><button className="text-button" onClick={() => chat(`Tôi muốn biết thêm về dịch vụ ${s.name}.`)}>Hỏi thêm ↗</button><a href="#/pricing">Xem bảng giá</a></div></article>)}</div></section>}
        {page === 'pricing' && <section className="page-section"><div className="pricing-toolbar"><label>Chọn chi nhánh<select value={branch} onChange={e => setBranch(e.target.value)}><option value="">Tất cả chi nhánh</option>{catalog?.branches.map(b => <option key={b.branch_id} value={b.branch_id}>{b.name}</option>)}</select></label><p>Giá được đối chiếu theo ngày {catalog ? date(catalog.as_of) : '…'}.<br />Niêm yết theo từng dịch vụ và chi nhánh.</p></div>{status}{catalog && <><div className="price-table-wrap"><table><caption className="sr-only">Bảng giá dịch vụ theo chi nhánh</caption><thead><tr><th scope="col">Dịch vụ</th><th scope="col">Chi nhánh</th><th scope="col">Mức giá</th><th scope="col">Hiệu lực</th></tr></thead><tbody>{catalog.prices.filter(p => !branch || p.branch_id === branch).map(p => <tr key={p.price_id}><th scope="row">{catalog.services.find(s => s.service_id === p.service_id)?.name}</th><td>{catalog.branches.find(b => b.branch_id === p.branch_id)?.name}</td><td className="price-value">{money(p.price)}</td><td>Từ {date(p.effective_from)}{p.effective_to && ` đến ${date(p.effective_to)}`}</td></tr>)}</tbody></table></div>{!catalog.prices.filter(p => !branch || p.branch_id === branch).length && <p className="data-status">Chưa có mức giá hiện hành được công bố cho lựa chọn này.</p>}{catalog.warnings.map(w => <p key={w} className="notice">{w}</p>)}<p className="notice">Có giá niêm yết không đồng nghĩa lịch hẹn đã được xác nhận. Bạn có thể hỏi thêm để làm rõ dịch vụ và chi nhánh.</p></>}</section>}
        {page === 'about' && <section className="about-layout page-section"><div className="about-art"><ClinicIllustration /></div><div><p className="eyebrow">MỘT ĐIỂM CHẠM GẦN GŨI</p><h2>Thông tin dễ tìm.<br />Ý kiến được lắng nghe.</h2><p>CareConnect Clinic là phòng khám giả lập trong dự án CareConnect AI. Website giúp bạn tìm hiểu dịch vụ, đối chiếu bảng giá và gửi câu hỏi hoặc phản hồi trong cùng một cuộc trò chuyện.</p><p>Trợ lý hỗ trợ thông tin hành chính. Các nội dung chuyên môn, lịch hẹn và yêu cầu cần xác minh phải được người phù hợp kiểm tra; gửi tin qua chat chưa phải xác nhận thao tác hoàn tất.</p><a className="button" href="#/contact">Tìm hiểu các chi nhánh ↗</a></div></section>}
        {page === 'contact' && <section className="page-section">{status}<div className="branch-grid">{catalog?.branches.map(b => <article className="branch-card" key={b.branch_id}><span className="card-kicker">CHI NHÁNH</span><h2>{b.name}</h2><address>{b.address}</address>{b.phone && <p>Số liên hệ trong dữ liệu giả lập: <b>{b.phone}</b></p>}<h3>Giờ hoạt động</h3>{b.working_hours.map(h => <div className="hours-row" key={h.day_of_week}><span>{['Thứ Hai', 'Thứ Ba', 'Thứ Tư', 'Thứ Năm', 'Thứ Sáu', 'Thứ Bảy', 'Chủ nhật'][h.day_of_week]}</span><span>{h.closed ? 'Đóng cửa' : `${h.open_time} – ${h.close_time}`}</span></div>)}<button className="text-button" onClick={() => chat(`Tôi muốn hỏi thông tin tại chi nhánh ${b.name}.`)}>Hỏi về chi nhánh ↗</button></article>)}</div><p className="notice">Giờ hiển thị theo múi giờ Việt Nam. Giờ mở cửa không đồng nghĩa mọi dịch vụ còn suất. Các số liên hệ và địa chỉ trên đây thuộc bộ dữ liệu giả lập.</p></section>}
        {page === 'faq' && <section className="faq-list page-section">{status}{catalog?.faq.map(f => <details key={f.id}><summary>{f.question}</summary><p>{f.answer}</p></details>)}</section>}
      </>}
      <section className="contact-band"><div><p className="eyebrow">CARECONNECT Ở ĐÂY ĐỂ LẮNG NGHE</p><h2>Bạn còn điều muốn hỏi?</h2><p>Trao đổi thông tin hoặc gửi phản hồi ngay trong cuộc trò chuyện.</p></div><button className="button light" onClick={() => chat()}>Mở cuộc trò chuyện <span aria-hidden="true">↗</span></button></section>
    </main>
    <footer className="site-footer"><div className="footer-brand">CareConnect <small>CLINIC</small></div><p>Phòng khám và thông tin hoàn toàn giả lập.<br />Không dùng để tư vấn điều trị hoặc xác nhận đặt lịch thực tế.</p><div><a href="#/faq">Câu hỏi thường gặp</a><a href="#/contact">Liên hệ & giờ hoạt động</a><a href="#/employee">Không gian nhân viên</a></div><small>CareConnect AI · Môi trường phát triển</small></footer>
    <ChatWidget ref={widget} />
  </>;
}

export default function App() {
 const [admin, setAdmin] = useState(() => /^#\/admin(?:\/|$)/.test(location.hash));
 useEffect(() => { const changed = () => setAdmin(/^#\/admin(?:\/|$)/.test(location.hash));window.addEventListener('hashchange', changed);return () => window.removeEventListener('hashchange', changed); }, []);
 const [employee, setEmployee] = useState(() => /^#\/employee(?:\/|$)/.test(location.hash));
 useEffect(() => { const changed = () => setEmployee(/^#\/employee(?:\/|$)/.test(location.hash));window.addEventListener('hashchange', changed);return () => window.removeEventListener('hashchange', changed); }, []);
 const [knowledge, setKnowledge] = useState(() => /^#\/knowledge(?:\/|$)/.test(location.hash));
 useEffect(() => { const changed = () => setKnowledge(/^#\/knowledge(?:\/|$)/.test(location.hash));window.addEventListener('hashchange', changed);return () => window.removeEventListener('hashchange', changed); }, []);
 return admin ? <AdminDashboard /> : knowledge ? <KnowledgeDashboard /> : employee ? <EmployeeDashboard /> : <ClinicWebsite />;
}

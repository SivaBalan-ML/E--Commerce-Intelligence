/* Solewise: fictional demo shoe shop backed by the local Solewise demo server. */
(() => {
  'use strict';

  const $ = id => document.getElementById(id);
  const view = $('view');
  const esc = value => String(value).replace(/[&<>"']/g, ch => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch]));
  const money = n => '₹' + Number(n).toLocaleString('en-IN');
  const when = iso => new Date(iso).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' });

  let products = [];
  let shoppers = [];
  let customerId = '';
  let notifications = [];
  let inboxSignature = '';
  let category = 'All';
  let search = '';
  let sort = 'featured';
  let lastOrder = null;
  let firstSync = true;
  let syncing = false;
  const seen = new Set();

  async function api(path, body) {
    const options = body ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : {};
    let response;
    try {
      response = await fetch(path, options);
    } catch (error) {
      $('offline').hidden = false;
      throw new Error('The demo server is not responding.');
    }
    $('offline').hidden = true;
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.error || 'Request failed.');
    return data;
  }

  // Cart and shopper choice live in sessionStorage so two tabs can act as two shoppers.
  const store = {
    get(key) { try { return sessionStorage.getItem(key); } catch (error) { return null; } },
    set(key, value) { try { sessionStorage.setItem(key, value); } catch (error) { /* storage blocked */ } }
  };
  const carts = {};
  function cart() {
    if (!carts[customerId]) {
      let saved = {};
      try { saved = JSON.parse(store.get('lt-cart-' + customerId)) || {}; } catch (error) { saved = {}; }
      carts[customerId] = saved;
    }
    return carts[customerId];
  }
  function saveCart() {
    store.set('lt-cart-' + customerId, JSON.stringify(cart()));
    updateCartCount();
  }
  const cartLines = () => products.filter(p => cart()[p.id]).map(p => ({ product: p, qty: cart()[p.id] }));

  // One size per pair in the bag, remembered for this tab.
  const sizeOf = id => Number(store.get(`sw-size-${customerId}-${id}`)) || 8;

  function updateCartCount() {
    const total = cartLines().reduce((sum, line) => sum + line.qty, 0);
    $('cartCount').textContent = total;
    $('cartCount').hidden = !total;
  }

  let toastTimer;
  function toast(message) {
    $('toast').textContent = message;
    $('toast').classList.add('show');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => $('toast').classList.remove('show'), 3200);
  }

  function track(type, productId) {
    const body = { customerId, type };
    if (productId) body.productId = productId;
    api('/api/events', body).catch(() => {});
  }

  /* Shoe artwork, drawn here so no outside photos are needed. */
  function shoeArt(p) {
    if (p.photo) return `<img src="${esc(p.photo)}" alt="">`;
    const [upper, panel, accent, sole] = p.colours;
    const tall = p.shape === 'high' || p.shape === 'mid';
    const top = p.shape === 'high' ? 34 : 56;
    const body = tall
      ? `M54 162 C47 124 46 ${top + 40} 56 ${top} C80 ${top - 10} 112 ${top - 6} 128 ${top + 6} C132 70 142 82 160 82 L182 72 C198 92 232 112 268 122 C322 132 358 140 366 162 Z`
      : 'M54 162 C46 132 46 102 60 82 C74 74 94 80 106 94 C122 106 142 102 158 86 L182 72 C198 92 232 112 268 122 C322 132 358 140 366 162 Z';
    const collar = tall ? `M58 ${top + 2} C80 ${top + 14} 108 ${top + 14} 127 ${top + 8}` : 'M62 85 C80 104 128 108 158 87';
    const runner = p.shape === 'runner';
    const midsole = runner
      ? 'M44 156 L368 158 C384 168 374 187 346 189 C300 198 112 200 72 193 C48 188 40 172 44 156 Z'
      : 'M50 160 L368 160 C378 168 374 182 360 185 L72 187 C56 186 46 176 50 160 Z';
    const rugged = p.shape === 'trail' || p.shape === 'mid';
    const lugs = rugged ? Array.from({ length: 10 }, (_, i) => `<path d="M${76 + i * 29} 186 h19 l-4 12 h-11 Z" fill="#171717"/>`).join('') : '';
    const laces = p.shape === 'slip'
      ? `<path d="M150 94 L196 84 C206 100 214 112 224 118 L168 124 Z" fill="${panel}"/>` + [0, 1, 2, 3].map(i => `<path d="M${164 + i * 13} ${94 - i * 2} l10 28" stroke="${accent}" stroke-width="3"/>`).join('')
      : [0, 1, 2, 3, 4].map(i => `<path d="M${180 + i * 17} ${80 + i * 9} l-17 ${15 - i}" stroke="${accent}" stroke-width="6" stroke-linecap="round"/>`).join('');
    return `<svg viewBox="30 10 360 200" aria-hidden="true">
      <ellipse cx="208" cy="199" rx="170" ry="8" fill="#000" opacity=".18"/>
      <path d="${body}" fill="${upper}" stroke="#00000055" stroke-width="2"/>
      <path d="M54 162 C47 134 47 106 58 ${tall ? top + 28 : 88} C80 104 94 130 98 162 Z" fill="${panel}"/>
      <path d="M290 162 C296 138 320 131 340 138 C357 144 365 152 366 162 Z" fill="${panel}"/>
      <path d="M98 154 C150 150 188 116 266 124 C236 138 214 160 160 162 L100 162 Z" fill="${panel}"/>
      <path d="M116 156 C160 150 192 126 240 128" fill="none" stroke="${accent}" stroke-width="7" stroke-linecap="round"/>
      <path d="M158 86 C158 64 176 54 192 64 L182 74 Z" fill="${panel}"/>
      <path d="${collar}" fill="none" stroke="#141414" stroke-width="9" stroke-linecap="round"/>
      <path d="M66 152 C120 144 230 150 356 154" fill="none" stroke="#00000040" stroke-width="2" stroke-dasharray="5 5"/>
      ${laces}${lugs}
      <path d="${midsole}" fill="${sole}" stroke="#00000055" stroke-width="2"/>
      <path d="M62 ${runner ? 176 : 172} C130 ${runner ? 188 : 176} 280 ${runner ? 186 : 176} 366 170" fill="none" stroke="${runner ? accent : '#00000033'}" stroke-width="${runner ? 5 : 2}"/>
    </svg>`;
  }

  const off = p => Math.round((1 - p.price / p.was) * 100);
  const art = (p, tag = 'a') => tag === 'a'
    ? `<a class="art" href="#/product/${esc(p.id)}" aria-label="View ${esc(p.name)}">${shoeArt(p)}</a>`
    : `<div class="art">${shoeArt(p)}</div>`;
  const prices = p => `<span><span class="price">${money(p.price)}</span><span class="was">${money(p.was)}</span></span>`;

  function renderGrid() {
    const term = search.trim().toLowerCase();
    const shown = products.filter(p => (category === 'All' || p.category === category) && (!term || p.name.toLowerCase().includes(term)));
    if (sort === 'low') shown.sort((a, b) => a.price - b.price);
    if (sort === 'off') shown.sort((a, b) => off(b) - off(a));
    $('pairCount').textContent = `${shown.length} pair${shown.length === 1 ? '' : 's'}`;
    $('grid').innerHTML = shown.length ? shown.map(p => `
      <article class="product">
        <div style="position:relative"><span class="tag">-${off(p)}%</span><span class="number">${String(products.indexOf(p) + 1).padStart(2, '0')}</span>${art(p)}</div>
        <div class="product-body">
          <p class="kind">${esc(p.category)}</p>
          <h3><a href="#/product/${esc(p.id)}">${esc(p.name)}</a></h3>
          <div class="price-row">${prices(p)}<button type="button" class="btn small" data-add="${esc(p.id)}" aria-label="Add ${esc(p.name)} to bag"><i class="ph ph-plus"></i>Add</button></div>
        </div>
      </article>`).join('') : '<p class="kind">No pair matches that.</p>';
  }

  function renderShop() {
    const categories = ['All', ...new Set(products.map(p => p.category))];
    const hero = products[0];
    const picks = [products[2], products[3], products[7]].filter(Boolean);
    view.innerHTML = `
      <section class="hero">
        <div>
          <p class="label dot">The demo sale of the year</p>
          <h1>Black<span>Friday.</span></h1>
          <p>Your daily pairs and your weekend pairs, all marked down. Made-up shoes, pretend checkout.</p>
          <button type="button" class="btn solid" data-scroll="sale">Shop the sale <i class="ph ph-arrow-up-right"></i></button>
        </div>
        <div class="hero-art">${shoeArt(hero)}<div class="burst"><small>Up to</small><strong>${Math.max(...products.map(off))}%</strong><small>off</small></div></div>
      </section>
      <div class="strip" aria-hidden="true">${categories.slice(1).map(c => `<span>${esc(c)}</span>`).join('')}</div>
      <section class="wrap" id="sale">
        <div class="section-head">
          <div><p class="label">The sale selection</p><h2>Big deals. No misses.</h2><p>Runners, courts, trail pairs and slip-ons.</p></div>
        </div>
        <div class="filters" role="group" aria-label="Filter by type">
          ${categories.map(c => `<button type="button" class="chip" data-category="${esc(c)}" aria-pressed="${c === category}">${esc(c)}</button>`).join('')}
        </div>
        <div class="toolbar">
          <input type="search" id="search" placeholder="Find your pair" aria-label="Find your pair" value="${esc(search)}">
          <p class="kind" id="pairCount"></p>
          <select id="sort" aria-label="Sort">
            <option value="featured">Featured</option><option value="low">Lowest price</option><option value="off">Biggest discount</option>
          </select>
        </div>
        <div class="products" id="grid"></div>
      </section>
      <section class="split">
        <div class="split-art">${shoeArt(products[3] || hero)}</div>
        <div class="split-copy">
          <p class="label dot">Staff picks</p>
          <h2>Built for the street.<span>Ready for the hill.</span></h2>
          ${picks.map(p => `<a class="pick" href="#/product/${esc(p.id)}">${`<span class="art">${shoeArt(p)}</span>`}<b>${esc(p.name)}</b>${prices(p)}</a>`).join('')}
        </div>
      </section>
      <section class="callout">
        <div class="wrap">
          <div><p class="label">The inside track</p><h2>First in.<br>Best pairs.</h2></div>
          <div><p>Messages from the store land in your inbox. No email address needed.</p><button type="button" class="btn dark" data-inbox="open">Open my inbox <i class="ph ph-arrow-up-right"></i></button></div>
        </div>
      </section>
      <section class="wrap faq">
        <div><p class="label">Good to know</p><h2>No guesswork.<br>Just good pairs.</h2></div>
        <div>
          <details><summary>Is this a real shop?</summary><p>No. It is a college demo. The shoes, prices and shoppers are made up.</p></details>
          <details><summary>Do I pay anything?</summary><p>No. Checkout is simulated and asks for no payment or address details.</p></details>
          <details><summary>Which sizes can I choose?</summary><p>UK 6 to 12. Pairs added from the list use UK 8; open a pair to choose another size.</p></details>
          <details><summary>Where do my actions go?</summary><p>Views, bag changes and orders show on the Solewise admin site on this computer.</p></details>
        </div>
      </section>`;
    $('sort').value = sort;
    renderGrid();
  }

  function renderProduct(p) {
    view.innerHTML = `
      <div class="wrap">
        <a class="back" href="#/">← All pairs</a>
        <section class="detail">
          <div style="position:relative"><span class="tag">-${off(p)}%</span>${art(p, 'div')}</div>
          <div>
            <p class="label">${esc(p.category)}</p>
            <h1>${esc(p.name)}</h1>
            <p>${prices(p)}</p>
            <p>${esc(p.summary)}</p>
            <ul>${p.details.map(d => `<li>${esc(d)}</li>`).join('')}</ul>
            <p class="kind">UK size</p>
            <div class="sizes" role="group" aria-label="UK size">${[6, 7, 8, 9, 10, 11, 12].map(n => `<button type="button" class="chip size" data-size="${n}" data-for="${esc(p.id)}" aria-pressed="${n === sizeOf(p.id)}">${n}</button>`).join('')}</div>
            <button type="button" class="btn solid wide" data-add="${esc(p.id)}">Add to bag <i class="ph ph-arrow-up-right"></i></button>
            <p class="notice" style="margin-top:18px">Made-up product for demonstration. Nothing will be shipped.</p>
          </div>
        </section>
      </div>`;
  }

  function renderCart() {
    const lines = cartLines();
    if (!lines.length) {
      view.innerHTML = `<div class="wrap"><div class="panel empty"><i class="ph ph-handbag"></i><h2>Your bag is empty</h2><a class="btn solid" href="#/">Shop the sale</a></div></div>`;
      return;
    }
    const total = lines.reduce((sum, l) => sum + l.product.price * l.qty, 0);
    view.innerHTML = `
      <div class="wrap">
        <h1>Your bag</h1>
        <div class="cart">
          <section class="panel">
            ${lines.map(({ product: p, qty }) => `
              <div class="line">
                ${art(p)}
                <div class="line-name"><b>${esc(p.name)}</b><small>UK ${sizeOf(p.id)} · ${money(p.price)} each</small></div>
                <div class="qty">
                  <button type="button" data-qty="${esc(p.id)}" data-step="-1" aria-label="One less ${esc(p.name)}" ${qty <= 1 ? 'disabled' : ''}>−</button>
                  <span>${qty}</span>
                  <button type="button" data-qty="${esc(p.id)}" data-step="1" aria-label="One more ${esc(p.name)}" ${qty >= 10 ? 'disabled' : ''}>+</button>
                </div>
                <b>${money(p.price * qty)}</b>
                <button type="button" class="link" data-remove="${esc(p.id)}">Remove</button>
              </div>`).join('')}
          </section>
          <section class="panel">
            <h2>Checkout</h2>
            <p class="notice"><b>Simulated checkout.</b> No payment or address details are asked for, nothing is charged and nothing is shipped.</p>
            <div class="total"><span>Total</span><span>${money(total)}</span></div>
            <button type="button" class="btn solid wide" id="placeOrder">Place simulated order</button>
          </section>
        </div>
      </div>`;
  }

  const orderCard = order => `
    <article class="panel order">
      <div class="order-head"><h3>Order ${esc(order.id)}</h3><span class="tag">Simulated</span></div>
      <small>${esc(when(order.at))}</small>
      <p>${order.items.map(i => `${esc(i.qty)} × ${esc(i.name)}`).join('<br>')}</p>
      <b class="price">${money(order.total)}</b>
    </article>`;

  function renderConfirmation() {
    if (!lastOrder || lastOrder.customerId !== customerId) { location.hash = '#/orders'; return; }
    view.innerHTML = `
      <div class="wrap">
        <div class="panel empty"><i class="ph ph-check-circle"></i><h2>Simulated order placed</h2>
          <p>No money moved and nothing will arrive. The Solewise admin site can now see this sample order.</p></div>
        <div style="margin-top:16px">${orderCard(lastOrder)}<a class="btn solid" href="#/">Keep browsing</a></div>
      </div>`;
  }

  let ordersShown = '';
  async function renderOrders(quiet) {
    const id = customerId;
    if (!quiet) view.innerHTML = '<p class="loading">Loading your orders…</p>';
    try {
      const data = await api('/api/me?customer=' + encodeURIComponent(id));
      if (id !== customerId || route().name !== 'orders') return;
      const signature = id + data.orders.map(o => o.id).join();
      if (quiet && signature === ordersShown) return;
      ordersShown = signature;
      view.innerHTML = `<div class="wrap"><h1>My orders</h1><p class="kind">${esc(data.orders.length)} order${data.orders.length === 1 ? '' : 's'} by ${esc(data.customer.name)}. All orders in this demo are simulated.</p>` +
        (data.orders.length ? data.orders.map(orderCard).join('') : '<div class="panel empty"><i class="ph ph-receipt"></i><p>No orders yet.</p></div>') + '</div>';
    } catch (error) {
      if (!quiet) view.innerHTML = `<p class="loading">${esc(error.message)}</p>`;
    }
  }

  function route() {
    const [name = '', id = ''] = location.hash.replace(/^#\/?/, '').split('/');
    return { name: name || 'shop', id };
  }

  function render() {
    const { name, id } = route();
    document.querySelectorAll('[data-nav]').forEach(a => a.classList.toggle('active', a.dataset.nav === name));
    const product = name === 'product' && products.find(p => p.id === id);
    if (product) renderProduct(product);
    else if (name === 'cart') renderCart();
    else if (name === 'orders') renderOrders();
    else if (name === 'confirmation') renderConfirmation();
    else renderShop();
    return product;
  }

  function navigate() {
    const product = render();
    if (product) track('view_product', product.id);
    window.scrollTo(0, 0);
  }

  function addToCart(id) {
    const product = products.find(p => p.id === id);
    if (!product) return;
    if ((cart()[id] || 0) >= 10) { toast('10 pairs is the most you can add of one style.'); return; }
    cart()[id] = (cart()[id] || 0) + 1;
    saveCart();
    track('add_to_cart', id);
    toast(product.name + ' added to your bag');
  }

  async function placeOrder(button) {
    const id = customerId;
    const items = cartLines().map(l => ({ productId: l.product.id, qty: l.qty, size: sizeOf(l.product.id) }));
    button.disabled = true;
    try {
      const data = await api('/api/checkout', { customerId: id, items });
      carts[id] = {};
      store.set('lt-cart-' + id, '{}');
      lastOrder = data.order;
      updateCartCount();
      if (id === customerId) location.hash = '#/confirmation';
    } catch (error) {
      button.disabled = false;
      toast(error.message);
    }
  }

  view.addEventListener('click', event => {
    const button = event.target.closest('button');
    if (!button) return;
    if (button.dataset.category) {
      category = button.dataset.category;
      view.querySelectorAll('[data-category]').forEach(b => b.setAttribute('aria-pressed', String(b === button)));
      renderGrid();
    }
    else if (button.dataset.scroll) $(button.dataset.scroll).scrollIntoView();
    else if (button.dataset.inbox) setInbox(true);
    else if (button.dataset.size) {
      store.set(`sw-size-${customerId}-${button.dataset.for}`, button.dataset.size);
      view.querySelectorAll('[data-size]').forEach(b => b.setAttribute('aria-pressed', String(b === button)));
    }
    else if (button.dataset.add) addToCart(button.dataset.add);
    else if (button.dataset.qty) {
      const id = button.dataset.qty;
      const step = Number(button.dataset.step);
      cart()[id] = Math.min(10, Math.max(1, cart()[id] + step));
      saveCart();
      track(step > 0 ? 'add_to_cart' : 'remove_from_cart', id);
      renderCart();
    } else if (button.dataset.remove) {
      delete cart()[button.dataset.remove];
      saveCart();
      track('remove_from_cart', button.dataset.remove);
      renderCart();
    } else if (button.id === 'placeOrder') placeOrder(button);
  });

  view.addEventListener('input', event => { if (event.target.id === 'search') { search = event.target.value; renderGrid(); } });
  view.addEventListener('change', event => { if (event.target.id === 'sort') { sort = event.target.value; renderGrid(); } });

  /* Inbox */
  function renderInbox() {
    const unread = notifications.filter(n => n.status !== 'read').length;
    $('inboxCount').textContent = unread;
    $('inboxCount').hidden = !unread;
    $('inboxBtn').setAttribute('aria-label', unread ? `Notifications, ${unread} unread` : 'Notifications');
    $('inboxList').innerHTML = notifications.length ? notifications.map(n => `
      <article class="message ${n.status === 'read' ? '' : 'unread'}">
        <h3>${esc(n.title)}</h3>
        <p>${esc(n.message)}</p>
        <small>${esc(when(n.sentAt))}${n.status === 'read' ? '' : ' · New'}</small>
      </article>`).join('') : '<div class="empty"><i class="ph ph-envelope-open"></i><p>No messages yet.</p></div>';
  }

  function setNotifications(list) {
    const signature = customerId + JSON.stringify(list.map(n => [n.id, n.status]));
    notifications = list;
    if (signature === inboxSignature) return;
    inboxSignature = signature;
    renderInbox();
  }

  async function markRead() {
    const id = customerId;
    const ids = notifications.filter(n => n.status !== 'read').map(n => n.id);
    if (!ids.length || $('inbox').hidden) return;
    try {
      const data = await api('/api/inbox/read', { customerId: id, ids });
      if (id === customerId) setNotifications(data.notifications);
    } catch (error) { /* retried on the next sync */ }
  }

  async function sync() {
    if (syncing || !customerId) return;
    syncing = true;
    const id = customerId;
    try {
      const data = await api('/api/inbox/sync', { customerId: id });
      if (id === customerId) {
        const fresh = data.notifications.filter(n => !seen.has(n.id));
        fresh.forEach(n => seen.add(n.id));
        setNotifications(data.notifications);
        if (!firstSync && fresh.length && $('inbox').hidden) toast('New message: ' + fresh[0].title);
        firstSync = false;
        markRead();
      }
    } catch (error) { /* the offline banner is already showing */ }
    syncing = false;
  }

  function setInbox(open) {
    $('inbox').hidden = !open;
    $('inboxBtn').setAttribute('aria-expanded', String(open));
    if (open) { $('inboxClose').focus(); markRead(); }
    else $('inboxBtn').focus();
  }
  $('inboxBtn').addEventListener('click', () => setInbox($('inbox').hidden));
  $('inboxClose').addEventListener('click', () => setInbox(false));
  document.addEventListener('keydown', event => { if (event.key === 'Escape' && !$('inbox').hidden) setInbox(false); });

  /* Shopper */
  function setShopper(id) {
    customerId = id;
    $('shopper').value = id;
    store.set('lt-shopper', id);
    history.replaceState(null, '', '?customer=' + encodeURIComponent(id) + location.hash);
    notifications = [];
    inboxSignature = '';
    firstSync = true;
    seen.clear();
    renderInbox();
    updateCartCount();
    if (!store.get('lt-signed-in-' + id)) {
      store.set('lt-signed-in-' + id, '1');
      track('sign_in');
    }
    navigate();
    sync();
  }

  $('shopper').addEventListener('change', event => {
    if (route().name === 'confirmation') location.hash = '#/';
    setShopper(event.target.value);
  });

  async function start() {
    try {
      const data = await api('/api/catalog');
      products = data.products;
      shoppers = data.shoppers;
    } catch (error) {
      view.innerHTML = `<p class="loading">${esc(error.message)} Retrying…</p>`;
      setTimeout(start, 4000);
      return;
    }
    $('shopper').innerHTML = shoppers.map(s => `<option value="${esc(s.id)}">${esc(s.name)}</option>`).join('');
    $('shopper').disabled = false;
    const wanted = [new URLSearchParams(location.search).get('customer'), store.get('lt-shopper')]
      .find(id => shoppers.some(s => s.id === id));
    window.addEventListener('hashchange', navigate);
    setShopper(wanted || shoppers[0].id);
    setInterval(sync, 3000);
    // an order added elsewhere appears without reloading the page
    setInterval(() => { if (route().name === 'orders') renderOrders(true); }, 5000);
  }

  start();
})();

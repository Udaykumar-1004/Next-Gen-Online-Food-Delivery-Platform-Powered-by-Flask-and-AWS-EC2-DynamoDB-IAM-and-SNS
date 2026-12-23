import React, { useEffect, useMemo, useState } from "react";
import { createRoot } from "react-dom/client";
import { api, money } from "./api";
import "./index.css";

const statusColors = {
  PLACED:"bg-amber-100 text-amber-800", ACCEPTED:"bg-blue-100 text-blue-800",
  PREPARING:"bg-violet-100 text-violet-800", READY:"bg-emerald-100 text-emerald-800",
  OUT_FOR_DELIVERY:"bg-sky-100 text-sky-800", DELIVERED:"bg-green-100 text-green-800",
  CANCELLED:"bg-rose-100 text-rose-800"
};
function App() {
  const [user, setUser] = useState(() => JSON.parse(localStorage.getItem("food_user") || "null"));
  const [mode, setMode] = useState("login");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [restaurants, setRestaurants] = useState([]);
  const [selected, setSelected] = useState(null);
  const [menu, setMenu] = useState([]);
  const [cart, setCart] = useState([]);
  const [orders, setOrders] = useState([]);
  const [available, setAvailable] = useState([]);
  const [restaurantMenu, setRestaurantMenu] = useState([]);
  const [loading, setLoading] = useState(false);

  const refresh = async () => {
    if (!user) return;
    try {
      if (user.role === "customer") {
        const [r, o] = await Promise.all([api("/restaurants"), api("/orders/my")]);
        setRestaurants(r); setOrders(o);
      } else if (user.role === "restaurant") {
        const [o, m] = await Promise.all([api("/orders/my"), api("/menu/my")]);
        setOrders(o); setRestaurantMenu(m);
      }
      else {
        const [o, a] = await Promise.all([api("/orders/my"), api("/orders/available")]);
        setOrders(o); setAvailable(a);
      }
    } catch (e) { setError(e.message); }
  };
  useEffect(() => { refresh(); }, [user]);
  useEffect(() => {
    if (!user) return;
    const id = setInterval(refresh, 7000); // near-real-time order refresh
    return () => clearInterval(id);
  }, [user]);
  const total = useMemo(() => cart.reduce((s, x) => s + x.price * x.quantity, 0), [cart]);

  async function submitAuth(e) {
    e.preventDefault(); setError(""); setNotice(""); setLoading(true);
    const form = new FormData(e.currentTarget);
    const body = Object.fromEntries(form.entries());
    try {
      if (mode === "register") {
        await api("/auth/register", { method:"POST", body:JSON.stringify(body) });
        setNotice("Account created. You can now log in."); setMode("login");
      } else {
        const result = await api("/auth/login", { method:"POST", body:JSON.stringify(body) });
        localStorage.setItem("food_token", result.token);
        localStorage.setItem("food_user", JSON.stringify(result.user));
        setUser(result.user);
      }
    } catch (e) { setError(e.message); }
    finally { setLoading(false); }
  }
  function logout() {
    localStorage.removeItem("food_token"); localStorage.removeItem("food_user");
    setUser(null); setCart([]); setSelected(null); setOrders([]);
  }
  async function openRestaurant(r) {
    setSelected(r);
    try { setMenu(await api(`/restaurants/${r.restaurant_id}/menu`)); }
    catch (e) { setError(e.message); }
  }
  function addToCart(item) {
    setCart(old => {
      const found = old.find(x => x.item_id === item.item_id);
      return found ? old.map(x => x.item_id === item.item_id ? {...x, quantity:x.quantity+1} : x)
                   : [...old, {...item, quantity:1, restaurant_id:selected.restaurant_id}];
    });
    setNotice(`${item.name} added to cart.`);
  }
  async function placeOrder() {
    setError(""); setLoading(true);
    try {
      await api("/orders", { method:"POST", body:JSON.stringify({
        restaurant_id:selected.restaurant_id,
        items:cart.map(x => ({item_id:x.item_id, quantity:x.quantity})),
        delivery_address:document.getElementById("delivery-address").value
      })});
      setCart([]); setNotice("Order placed successfully. Payment: Cash on Delivery.");
      setSelected(null); await refresh();
    } catch (e) { setError(e.message); }
    finally { setLoading(false); }
  }
  async function changeStatus(order, status) {
    setError("");
    try { await api(`/orders/${order.order_id}/status`, {method:"PATCH", body:JSON.stringify({status})}); setNotice("Order status updated."); await refresh(); }
    catch (e) { setError(e.message); }
  }
  async function addMenu(e) {
    e.preventDefault(); const form = e.currentTarget; const f = new FormData(form);
    try { await api("/menu", {method:"POST", body:JSON.stringify(Object.fromEntries(f.entries()))}); form.reset(); setNotice("Menu item added."); setRestaurantMenu(await api("/menu/my")); }
    catch (e) { setError(e.message); }
  }
  async function toggleAvailability(item) {
    try { await api(`/menu/${item.item_id}`, {method:"PATCH", body:JSON.stringify({available:!item.available})}); setNotice("Availability updated."); setRestaurantMenu(await api("/menu/my")); }
    catch (e) { setError(e.message); }
  }

  if (!user) return <div className="min-h-screen bg-gradient-to-br from-orange-50 via-white to-rose-50 flex items-center justify-center p-4">
    <div className="w-full max-w-md rounded-3xl bg-white p-8 shadow-xl border border-orange-100">
      <div className="text-3xl font-black text-orange-600">🍲 CloudBite</div>
      <p className="mt-2 text-slate-500">A smarter way to order, prepare and deliver.</p>
      <div className="mt-6 flex rounded-xl bg-slate-100 p-1">
        <button onClick={()=>setMode("login")} className={`flex-1 rounded-lg p-2 ${mode==="login"?"bg-white shadow font-semibold":""}`}>Login</button>
        <button onClick={()=>setMode("register")} className={`flex-1 rounded-lg p-2 ${mode==="register"?"bg-white shadow font-semibold":""}`}>Register</button>
      </div>
      <form onSubmit={submitAuth} className="mt-5 space-y-3">
        {mode==="register" && <input name="name" required placeholder="Full name" className="field"/>}
        <input name="email" type="email" required placeholder="Email address" className="field"/>
        <input name="password" type="password" minLength="8" required placeholder="Password (min 8 characters)" className="field"/>
        {mode==="register" && <>
          <select name="role" className="field"><option value="customer">Customer</option><option value="restaurant">Restaurant</option><option value="delivery">Delivery partner</option></select>
          <input name="restaurant_name" placeholder="Restaurant name (restaurant accounts only)" className="field"/>
          <input name="address" placeholder="Restaurant address (optional)" className="field"/>
        </>}
        <button disabled={loading} className="w-full rounded-xl bg-orange-600 py-3 font-bold text-white hover:bg-orange-700">{loading?"Please wait…":mode==="login"?"Login":"Create account"}</button>
      </form>
      {notice && <p className="mt-4 text-sm text-green-700">{notice}</p>}
      {error && <p className="mt-4 text-sm text-red-600">{error}</p>}
      <p className="mt-5 text-xs text-slate-400">Demo project. Use a separate account for each role.</p>
    </div>
    <style>{`.field{width:100%;border:1px solid #dbe1ea;border-radius:12px;padding:12px;outline:none}.field:focus{border-color:#f97316;box-shadow:0 0 0 3px #ffedd5}`}</style>
  </div>;

  return <div className="min-h-screen">
    <header className="sticky top-0 z-10 border-b bg-white/95 backdrop-blur">
      <div className="mx-auto flex max-w-7xl items-center justify-between px-4 py-4">
        <div><div className="text-2xl font-black text-orange-600">🍲 CloudBite</div><div className="text-xs text-slate-500">AWS-powered food delivery</div></div>
        <div className="flex items-center gap-3"><div className="text-right"><div className="font-semibold">{user.name}</div><div className="text-xs capitalize text-slate-500">{user.role}</div></div><button onClick={logout} className="rounded-xl border px-3 py-2 text-sm hover:bg-slate-50">Logout</button></div>
      </div>
    </header>
    <main className="mx-auto max-w-7xl p-4 md:p-8">
      {error && <div className="mb-4 rounded-xl bg-red-50 p-3 text-red-700">{error}<button onClick={()=>setError("")} className="float-right">✕</button></div>}
      {notice && <div className="mb-4 rounded-xl bg-green-50 p-3 text-green-700">{notice}<button onClick={()=>setNotice("")} className="float-right">✕</button></div>}
      {user.role==="customer" && <CustomerView {...{restaurants,selected,menu,cart,total,orders,openRestaurant,addToCart,setCart,placeOrder,changeStatus,loading}}/>}
      {user.role==="restaurant" && <RestaurantView {...{orders,restaurantMenu,addMenu,toggleAvailability,changeStatus}}/>}
      {user.role==="delivery" && <DeliveryView {...{orders,available,changeStatus}}/>}
    </main>
  </div>;
}

function CustomerView(p) {
  return <div className="grid gap-8 lg:grid-cols-[1.4fr_.8fr]">
    <section>
      <div className="mb-6"><p className="font-semibold uppercase tracking-widest text-orange-600 text-xs">Good food, good mood</p><h1 className="mt-2 text-3xl font-black">Discover restaurants</h1><p className="mt-1 text-slate-500">Choose a restaurant and order your favourites.</p></div>
      {!p.selected ? <div className="grid gap-4 sm:grid-cols-2">
        {p.restaurants.map(r=><button key={r.restaurant_id} onClick={()=>p.openRestaurant(r)} className="rounded-2xl border bg-white p-5 text-left shadow-sm transition hover:-translate-y-1 hover:shadow-md"><div className="mb-4 flex h-28 items-center justify-center rounded-xl bg-gradient-to-br from-orange-100 to-rose-100 text-5xl">🍛</div><h3 className="text-lg font-bold">{r.name}</h3><p className="mt-1 text-sm text-slate-500">{r.description}</p><p className="mt-3 text-xs text-slate-400">{r.address}</p><span className="mt-4 inline-block text-sm font-bold text-orange-600">View menu →</span></button>)}
        {!p.restaurants.length && <p className="text-slate-500">No restaurants yet. Register a restaurant account to add one.</p>}
      </div> : <div><button onClick={()=>window.location.reload()} className="mb-4 text-sm font-semibold text-orange-600">← Back to restaurants</button><h2 className="mb-4 text-2xl font-bold">{p.selected.name} menu</h2><div className="space-y-3">{p.menu.map(item=><div key={item.item_id} className="flex items-center justify-between rounded-2xl border bg-white p-4"><div><h3 className="font-bold">{item.name}</h3><p className="text-sm text-slate-500">{item.description}</p><p className="mt-1 font-semibold">{money(item.price)}</p></div><button onClick={()=>p.addToCart(item)} className="rounded-xl bg-orange-600 px-4 py-2 text-sm font-bold text-white">Add +</button></div>)}</div></div>}
    </section>
    <aside className="space-y-6">
      <div className="rounded-2xl border bg-white p-5 shadow-sm"><h2 className="text-xl font-bold">Your cart <span className="text-sm text-slate-400">({p.cart.reduce((n,x)=>n+x.quantity,0)})</span></h2>
        {p.cart.map(x=><div key={x.item_id} className="mt-3 flex justify-between text-sm"><span>{x.name} × {x.quantity}</span><span>{money(x.price*x.quantity)}</span></div>)}
        <div className="mt-4 flex justify-between border-t pt-3 font-bold"><span>Total</span><span>{money(p.total)}</span></div>
        {p.cart.length>0 && <><label className="mt-4 block text-sm font-semibold">Delivery address</label><textarea id="delivery-address" className="mt-2 w-full rounded-xl border p-3 text-sm" rows="3" placeholder="Enter complete delivery address"/><p className="mt-2 text-xs text-slate-500">Payment: Cash on Delivery (COD)</p><button disabled={p.loading} onClick={p.placeOrder} className="mt-3 w-full rounded-xl bg-orange-600 py-3 font-bold text-white">Place order · {money(p.total)}</button></>}
        {!p.cart.length && <p className="mt-3 text-sm text-slate-500">Your cart is empty.</p>}
      </div>
      <div className="rounded-2xl border bg-white p-5 shadow-sm"><h2 className="text-xl font-bold">Your orders</h2><OrderList orders={p.orders} role="customer" changeStatus={p.changeStatus}/></div>
    </aside>
  </div>;
}
function OrderList({orders, role, changeStatus}) {
  if (!orders.length) return <p className="mt-3 text-sm text-slate-500">No orders to show yet.</p>;
  return <div className="mt-3 space-y-3">{orders.map(o=><div key={o.order_id} className="rounded-xl bg-slate-50 p-3"><div className="flex items-center justify-between gap-2"><b className="text-sm">{o.restaurant_name}</b><span className={`rounded-full px-2 py-1 text-xs font-bold ${statusColors[o.status]||"bg-slate-100"}`}>{o.status?.replaceAll("_"," ")}</span></div><p className="mt-1 text-xs text-slate-500">Order {o.order_id.slice(0,8)} · {money(o.total)} · COD</p><p className="mt-1 text-xs text-slate-600">{(o.items||[]).map(i=>`${i.name} × ${i.quantity}`).join(", ")}</p>{role==="customer" && o.status==="PLACED" && <button onClick={()=>changeStatus(o,"CANCELLED")} className="mt-2 text-xs font-semibold text-red-600">Cancel order</button>}</div>)}</div>;
}
function RestaurantView({orders,restaurantMenu,addMenu,toggleAvailability,changeStatus}) {
  return <div className="grid gap-8 lg:grid-cols-[.8fr_1.2fr]">
    <section className="rounded-2xl border bg-white p-6 shadow-sm"><h1 className="text-2xl font-black">Restaurant dashboard</h1><p className="mb-5 mt-1 text-sm text-slate-500">Add food items to your restaurant menu.</p><form onSubmit={addMenu} className="space-y-3"><input name="name" required placeholder="Food item name" className="field"/><input name="description" placeholder="Description" className="field"/><input name="price" type="number" min="1" step="0.01" required placeholder="Price (INR)" className="field"/><button className="w-full rounded-xl bg-orange-600 py-3 font-bold text-white">Add menu item</button></form><h2 className="mt-7 mb-3 text-lg font-bold">Your menu</h2><div className="space-y-2">{restaurantMenu.map(item=><div key={item.item_id} className="flex items-center justify-between gap-3 rounded-xl bg-slate-50 p-3"><div><b className="text-sm">{item.name}</b><p className="text-xs text-slate-500">{money(item.price)} · {item.available?"Available":"Hidden"}</p></div><button onClick={()=>toggleAvailability(item)} className="rounded-lg border px-3 py-2 text-xs font-semibold">{item.available?"Disable":"Enable"}</button></div>)}{!restaurantMenu.length&&<p className="text-sm text-slate-500">No menu items yet.</p>}</div></section>
    <section><h2 className="mb-4 text-2xl font-bold">Incoming orders</h2><div className="space-y-4">{orders.map(o=><div key={o.order_id} className="rounded-2xl border bg-white p-5 shadow-sm"><div className="flex flex-wrap justify-between gap-2"><b>Order {o.order_id.slice(0,8)}</b><span className={`rounded-full px-3 py-1 text-xs font-bold ${statusColors[o.status]}`}>{o.status}</span></div><p className="mt-2 text-sm text-slate-600">Customer: {o.customer_name} · {money(o.total)} · COD</p><p className="mt-1 text-sm">{o.items.map(i=>`${i.name} × ${i.quantity}`).join(", ")}</p><p className="mt-1 text-xs text-slate-500">Deliver to: {o.delivery_address}</p><div className="mt-4 flex flex-wrap gap-2">{o.status==="PLACED" && <><button onClick={()=>changeStatus(o,"ACCEPTED")} className="rounded-lg bg-green-600 px-3 py-2 text-sm font-bold text-white">Accept</button><button onClick={()=>changeStatus(o,"CANCELLED")} className="rounded-lg bg-red-100 px-3 py-2 text-sm font-bold text-red-700">Reject</button></>}{o.status==="ACCEPTED" && <button onClick={()=>changeStatus(o,"PREPARING")} className="rounded-lg bg-violet-600 px-3 py-2 text-sm font-bold text-white">Start preparing</button>}{o.status==="PREPARING" && <button onClick={()=>changeStatus(o,"READY")} className="rounded-lg bg-emerald-600 px-3 py-2 text-sm font-bold text-white">Mark ready for pickup</button>}</div></div>)}{!orders.length&&<p className="text-slate-500">No incoming orders yet.</p>}</div></section>
    <style>{`.field{width:100%;border:1px solid #dbe1ea;border-radius:12px;padding:12px;outline:none}.field:focus{border-color:#f97316}`}</style>
  </div>;
}
function DeliveryView({orders,available,changeStatus}) {
  return <div className="grid gap-8 lg:grid-cols-2"><section><h1 className="mb-4 text-2xl font-black">Available deliveries</h1><div className="space-y-3">{available.map(o=><div key={o.order_id} className="rounded-2xl border bg-white p-5"><b>{o.restaurant_name}</b><p className="mt-1 text-sm text-slate-500">Order {o.order_id.slice(0,8)} · {money(o.total)}</p><p className="mt-2 text-sm">{o.delivery_address}</p><button onClick={()=>changeStatus(o,"OUT_FOR_DELIVERY")} className="mt-3 rounded-xl bg-orange-600 px-4 py-2 font-bold text-white">Accept & start delivery</button></div>)}{!available.length&&<p className="text-slate-500">No ready orders available right now.</p>}</div></section><section><h2 className="mb-4 text-2xl font-bold">My deliveries</h2><div className="space-y-3">{orders.map(o=><div key={o.order_id} className="rounded-2xl border bg-white p-5"><div className="flex justify-between"><b>{o.restaurant_name}</b><span className={`rounded-full px-2 py-1 text-xs font-bold ${statusColors[o.status]}`}>{o.status}</span></div><p className="mt-2 text-sm">{o.delivery_address}</p>{o.status==="OUT_FOR_DELIVERY"&&<button onClick={()=>changeStatus(o,"DELIVERED")} className="mt-3 rounded-xl bg-green-600 px-4 py-2 font-bold text-white">Mark delivered</button>}</div>)}{!orders.length&&<p className="text-slate-500">You have not accepted any deliveries yet.</p>}</div></section></div>;
}
createRoot(document.getElementById("root")).render(<App/>);

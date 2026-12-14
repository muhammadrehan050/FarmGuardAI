import {useEffect, useRef} from 'react';
import * as L from 'leaflet';
import 'leaflet/dist/leaflet.css';
export default function LocationMapV2({location,geofence,live,vets,focusVet}:any){
 const host=useRef<HTMLDivElement>(null); const map=useRef<L.Map|null>(null); const layers=useRef<L.LayerGroup|null>(null);
 const markers=useRef<Map<string,L.CircleMarker>>(new Map());
 const c=location?.point?.coordinates; const lat=c?.[1], lng=c?.[0];
 useEffect(()=>{if(!host.current || !Number.isFinite(lat)||!Number.isFinite(lng))return;
 const m=L.map(host.current).setView([lat,lng],14); map.current=m;
 L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png',{maxZoom:19,attribution:'&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'}).addTo(m);
 layers.current=L.layerGroup().addTo(m); return ()=>{m.remove();map.current=null;layers.current=null;};},[lat,lng]);
 useEffect(()=>{const g=layers.current;if(!g)return;g.clearLayers();markers.current.clear();
 function point(a:any,b:any,label:string,color:string){if(!Number.isFinite(a)||!Number.isFinite(b))return; const text=document.createElement('span');text.textContent=label;L.circleMarker([a,b],{radius:8,color,fillOpacity:.9}).bindPopup(text).addTo(g!);}
 point(lat,lng,'Saved farm','#19834d');const f=geofence?.center?.coordinates;
 if(geofence?.enabled && f?.length===2 && Number.isFinite(geofence.radius_m))L.circle([f[1],f[0]],{radius:geofence.radius_m,color:'#19834d',fillOpacity:.12}).addTo(g);
 if(live){point(live.latitude,live.longitude,'Live device (not animal)','#2563eb');if(Number.isFinite(live.accuracy_m))L.circle([live.latitude,live.longitude],{radius:live.accuracy_m,color:'#2563eb',fillOpacity:.12}).addTo(g);}
 for(const v of vets||[]){
 if(!Number.isFinite(v.latitude)||!Number.isFinite(v.longitude))continue;
 const popup=document.createElement('div');popup.className='location-v4-popup';
 function line(value:string,tag='span'){const el=document.createElement(tag);el.textContent=value;popup.appendChild(el);}
 line(String(v.name||'Veterinary service'),'strong');line(`${v.distance_km ?? 'Unknown'} km · straight-line estimate`);
 if(v.address)line(String(v.address));line(v.phone ? `Phone: ${v.phone}` : 'Phone not listed');
 if(v.opening_hours)line(`Listed hours: ${v.opening_hours}`);
 function link(label:string,href:string){const el=document.createElement('a');el.textContent=label;el.href=href;el.target='_blank';el.rel='noopener noreferrer';popup.appendChild(el);}
 const phone=String(v.phone||'').replace(/[^+0-9]/g,'');if(/^\+?[0-9]{5,20}$/.test(phone))link('Call',`tel:${phone}`);
 if(typeof v.directions_url==='string' && v.directions_url.startsWith('https://www.google.com/maps/dir/'))link('Directions',v.directions_url);
 line('Public OSM listing · not verified by FarmGuardAI');
 const marker=L.circleMarker([v.latitude,v.longitude],{radius:9,color:'#b45309',fillOpacity:.9}).bindPopup(popup).addTo(g);markers.current.set(String(v.external_id),marker);
 }
 },[lat,lng,geofence,live,vets]);
 useEffect(()=>{if(!focusVet)return;const marker=markers.current.get(String(focusVet.id));if(marker&&map.current){map.current.setView(marker.getLatLng(),15);marker.openPopup();}},[focusVet]);
 if(!Number.isFinite(lat)||!Number.isFinite(lng))return null;
 return <div id="location-v4-map" style={{margin:'12px 0'}}><div ref={host} className="location-v4-map-host"/><small>Green: farm / boundary · Blue: live device / accuracy · Orange: public veterinary listing. Map tiles require internet.</small><div className="location-v4-map-status">{live ? `Live device accuracy: ${Math.round(live.accuracy_m)} m${geofence?.enabled ? ` · threshold ${geofence.max_accuracy_m} m · ${live.accuracy_m <= geofence.max_accuracy_m ? 'within accuracy threshold' : 'low accuracy'}` : ''}` : 'Live device tracking inactive'}</div><div className="location-v4-map-tools"><button type="button" className="secondary tiny" onClick={()=>map.current?.setView([lat,lng],16)}>Focus on farm</button><button type="button" className="secondary tiny" onClick={()=>{const m=map.current;if(!m)return;const pts:L.LatLngExpression[]=[[lat,lng]];for(const v of vets||[])if(Number.isFinite(v.latitude)&&Number.isFinite(v.longitude))pts.push([v.latitude,v.longitude]);if(live)pts.push([live.latitude,live.longitude]);m.fitBounds(L.latLngBounds(pts),{padding:[25,25],maxZoom:15});}}>Show all locations</button></div></div>;
}

import { transform } from 'ol/proj'

const WGS84 = 'EPSG:4326'
const WEB_MERC = 'EPSG:3857'

export function wgs84ToWebMerc(coord) {
  if (!Array.isArray(coord) || coord.length !== 2 ||
      typeof coord[0] !== 'number' || typeof coord[1] !== 'number') {
    throw new Error('wgs84ToWebMerc: 输入必须是[lon, lat]格式的数字数组')
  }
  return transform(coord, WGS84, WEB_MERC)
}

export function webMercToWgs84(coord) {
  if (!Array.isArray(coord) || coord.length !== 2 ||
      typeof coord[0] !== 'number' || typeof coord[1] !== 'number') {
    throw new Error('webMercToWgs84: 输入必须是[x, y]格式的数字数组')
  }
  return transform(coord, WEB_MERC, WGS84)
}

export function batchTransform(coords, direction = 'wgs84→merc') {
  if (!Array.isArray(coords)) throw new Error('batchTransform: 输入必须是坐标数组')
  const transformFn = direction === 'wgs84→merc' ? wgs84ToWebMerc : webMercToWgs84
  return coords.map(coord => transformFn(coord))
}

const PI = Math.PI
const a = 6378245.0
const ee = 0.00669342162296594323

function outOfChina(lon, lat) {
  return !(lon > 73.66 && lon < 135.05 && lat > 3.86 && lat < 53.55)
}
function transformLat(x, y) {
  let ret = -100.0 + 2.0 * x + 3.0 * y + 0.2 * y * y + 0.1 * x * y + 0.2 * Math.sqrt(Math.abs(x))
  ret += (20.0 * Math.sin(6.0 * x * PI) + 20.0 * Math.sin(2.0 * x * PI)) * 2.0 / 3.0
  ret += (20.0 * Math.sin(y * PI) + 40.0 * Math.sin(y / 3.0 * PI)) * 2.0 / 3.0
  ret += (160.0 * Math.sin(y / 12.0 * PI) + 320 * Math.sin(y * PI / 30.0)) * 2.0 / 3.0
  return ret
}
function transformLon(x, y) {
  let ret = 300.0 + x + 2.0 * y + 0.1 * x * x + 0.1 * x * y + 0.1 * Math.sqrt(Math.abs(x))
  ret += (20.0 * Math.sin(6.0 * x * PI) + 20.0 * Math.sin(2.0 * x * PI)) * 2.0 / 3.0
  ret += (20.0 * Math.sin(x * PI) + 40.0 * Math.sin(x / 3.0 * PI)) * 2.0 / 3.0
  ret += (150.0 * Math.sin(x / 12.0 * PI) + 300.0 * Math.sin(x / 30.0 * PI)) * 2.0 / 3.0
  return ret
}

export function wgs84ToGcj02(coord) {
  if (!Array.isArray(coord) || coord.length !== 2) {
    throw new Error('wgs84ToGcj02: 输入必须是[lon, lat]格式数组')
  }
  const [lon, lat] = coord
  if (outOfChina(lon, lat)) return [lon, lat]
  let dLat = transformLat(lon - 105.0, lat - 35.0)
  let dLon = transformLon(lon - 105.0, lat - 35.0)
  const radLat = lat / 180.0 * PI
  let magic = Math.sin(radLat)
  magic = 1 - ee * magic * magic
  const sqrtMagic = Math.sqrt(magic)
  dLat = (dLat * 180.0) / ((a * (1 - ee)) / (magic * sqrtMagic) * PI)
  dLon = (dLon * 180.0) / (a / sqrtMagic * Math.cos(radLat) * PI)
  return [lon + dLon, lat + dLat]
}

export function haversineKm(c1, c2) {
  if (!c1 || !c2) return 0
  const R = 6371
  const toRad = d => d * Math.PI / 180
  const dLat = toRad(c2[1] - c1[1])
  const dLon = toRad(c2[0] - c1[0])
  const a = Math.sin(dLat/2)**2 + Math.cos(toRad(c1[1])) * Math.cos(toRad(c2[1])) * Math.sin(dLon/2)**2
  return R * 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1-a))
}
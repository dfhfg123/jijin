import { useMemo, useState } from 'react'
import Chart, { PALETTE } from '../components/Chart'
import { CaliberNote, Card, Empty, Segmented } from '../components/ui'
import { fmt } from '../lib/format'

type Item = any

export default function PeerScatter({ items }: { items: Item[] }) {
  const [axis, setAxis] = useState<'vol' | 'dd'>('vol')
  const xKey = axis === 'vol' ? 'ann_vol_1y' : 'max_drawdown_1y'
  const xName = axis === 'vol' ? '年化波动 %' : '近1年最大回撤 %'

  const option = useMemo(() => {
    const data = (items || []).filter(
      (i) => Number.isFinite(Number(i[xKey])) && Number.isFinite(Number(i.range_ret)) && Number(i.aum_yi) > 0,
    )
    if (data.length < 2) return null
    const sizes = data.map((i) => Math.sqrt(Number(i.aum_yi)))
    const maxS = Math.max(...sizes)
    return {
      grid: { top: 34, left: 56, right: 26, bottom: 44 },
      tooltip: {
        trigger: 'item',
        formatter: (p: any) => {
          const i = data[p.dataIndex]
          return `<b>${i.fund_name}</b><br/>${i.fund_code} · ${i.sub_category || i.category_name}<br/>` +
            `${xName}: ${fmt(i[xKey], 2)}%<br/>区间收益: ${fmt(i.range_ret, 2)}%<br/>` +
            `规模: ${fmt(i.aum_yi, 2)} 亿元<br/>成立: ${i.inception_date || '—'}`
        },
      },
      xAxis: {
        type: 'value',
        name: xName, nameLocation: 'middle', nameGap: 28,
        nameTextStyle: { color: '#9A9484', fontSize: 10 },
        axisLine: { lineStyle: { color: '#D8D2C3' } },
        axisTick: { show: false },
        splitLine: { lineStyle: { color: '#EFEADF' } },
        axisLabel: { fontSize: 10, color: '#7A7468', formatter: (v: number) => `${fmt(v, 0)}%` },
      },
      yAxis: {
        type: 'value',
        name: '区间收益 %', nameTextStyle: { color: '#9A9484', fontSize: 10 },
        axisLine: { show: false }, axisTick: { show: false },
        splitLine: { lineStyle: { color: '#EFEADF' } },
        axisLabel: { fontSize: 10, color: '#7A7468', formatter: (v: number) => `${fmt(v, 0)}%` },
      },
      series: [
        {
          type: 'scatter',
          data: data.map((i) => ({
            value: [Number(i[xKey]), Number(i.range_ret)],
            itemStyle: { color: PALETTE[data.indexOf(i) % PALETTE.length], opacity: 0.82 },
          })),
          symbolSize: (val: number[]) => {
            const i = data.find((x) => Number(x[xKey]) === val[0] && Number(x.range_ret) === val[1])
            if (!i) return 10
            return Math.max(12, Math.min(44, (Math.sqrt(Number(i.aum_yi)) / maxS) * 44))
          },
          label: {
            show: data.length <= 6,
            position: 'top',
            fontSize: 9,
            color: '#7A7468',
            formatter: (p: any) => {
              const i = data[p.dataIndex]
              return String(i.fund_name).slice(0, 8)
            },
          },
          emphasis: { scale: 1.1 },
        },
      ],
    }
  }, [items, axis, xKey, xName])

  return (
    <Card
      eyebrow="B5 · 风险收益定位"
      title="规模—收益—风险散点"
      note="每个点=一只已选产品；横轴为风险，纵轴为同一区间收益，点面积表示产品规模。"
      right={
        <Segmented
          items={[
            { key: 'vol', label: '波动' },
            { key: 'dd', label: '回撤' },
          ]}
          value={axis}
          onChange={(k) => setAxis(k as 'vol' | 'dd')}
        />
      }
    >
      {option ? <Chart option={option as any} height={300} /> : <Empty text="至少选择 2 只有效风险指标的产品，才能形成散点" />}
      <CaliberNote>
        横轴仅为已选产品之间的相对定位，不构成全市场排名；波动与回撤分别衡量不同风险维度，切换后点位会重新排列。
        点面积按规模平方根缩放，避免超大产品压扁其他点；规模为产品明细样本口径。
      </CaliberNote>
    </Card>
  )
}

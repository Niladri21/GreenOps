import React from 'react'

export default function SectionHeader({ title, subtitle, badge, action }) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-3">
      <div>
        <div className="flex items-center gap-2.5 flex-wrap">
          <h3 className="text-base font-semibold tracking-tight theme-text-primary">
            {title}
          </h3>
          {badge}
        </div>
        {subtitle && (
          <p className="text-xs theme-text-secondary mt-0.5 leading-relaxed">
            {subtitle}
          </p>
        )}
      </div>
      {action && <div>{action}</div>}
    </div>
  )
}

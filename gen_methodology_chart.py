"""Generate methodology flowchart for paper (academic style)"""
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch
import numpy as np

# Korean font
plt.rcParams['font.family'] = 'Malgun Gothic'
plt.rcParams['axes.unicode_minus'] = False

fig, ax = plt.subplots(1, 1, figsize=(10, 14))
ax.set_xlim(0, 10)
ax.set_ylim(0, 14)
ax.axis('off')

# ── Colors ──
C_INPUT = '#E8F4FD'    # light blue
C_PROC = '#FFF3E0'     # light orange
C_OUTPUT = '#E8F5E9'   # light green
C_BORDER_IN = '#1565C0'
C_BORDER_PR = '#E65100'
C_BORDER_OUT = '#2E7D32'
C_ARROW = '#424242'
C_BG = '#FAFAFA'

fig.patch.set_facecolor('white')

def draw_box(ax, x, y, w, h, text, color, border_color, fontsize=8.5, bold=False):
    box = FancyBboxPatch((x, y), w, h,
                          boxstyle="round,pad=0.15",
                          facecolor=color, edgecolor=border_color, linewidth=1.5)
    ax.add_patch(box)
    weight = 'bold' if bold else 'normal'
    ax.text(x + w/2, y + h/2, text, ha='center', va='center',
            fontsize=fontsize, fontweight=weight, wrap=True,
            linespacing=1.4)

def draw_arrow(ax, x1, y1, x2, y2, text=None):
    ax.annotate('', xy=(x2, y2), xytext=(x1, y1),
                arrowprops=dict(arrowstyle='->', color=C_ARROW, lw=1.5))
    if text:
        mx, my = (x1+x2)/2, (y1+y2)/2
        ax.text(mx + 0.15, my, text, fontsize=7, color='#616161', style='italic')

# ── Title ──
ax.text(5, 13.6, 'GIS-to-SWMM Automated Model Generation',
        ha='center', va='center', fontsize=14, fontweight='bold')
ax.text(5, 13.2, 'Methodology Flowchart',
        ha='center', va='center', fontsize=10, color='#666666')

# ══════════ INPUT DATA (Row 0) ══════════
y0 = 12.0
draw_box(ax, 0.5, y0, 2.5, 0.85,
         'Manhole SHP\n(SB101)\nID, Elevation, XY',
         C_INPUT, C_BORDER_IN, fontsize=7.5)
draw_box(ax, 3.7, y0, 2.5, 0.85,
         'Network SHP\n(SB001)\nFrom/To, Diameter, n',
         C_INPUT, C_BORDER_IN, fontsize=7.5)
draw_box(ax, 6.9, y0, 2.5, 0.85,
         'DEM Raster\n(1m resolution)\nEPSG:5186',
         C_INPUT, C_BORDER_IN, fontsize=7.5)

# ── Arrows from inputs ──
draw_arrow(ax, 1.75, y0, 3.5, y0 - 0.6)
draw_arrow(ax, 4.95, y0, 5.0, y0 - 0.6)
draw_arrow(ax, 8.15, y0, 6.5, y0 - 0.6)

# ══════════ STEP 1: GIS Load (Row 1) ══════════
y1 = 10.4
draw_box(ax, 2.0, y1, 6.0, 0.9,
         'Step 1: GIS Load & Filter\n'
         'lenx > 0 | NaN/self-loop removal | Manning n mapping (mop_cde)\n'
         'Cross-section: SB001/SB030 -> RECT_OPEN, others -> CIRCULAR',
         C_PROC, C_BORDER_PR, fontsize=7.5, bold=True)

draw_arrow(ax, 5.0, y1, 5.0, y1 - 0.5)

# ══════════ STEP 2: Network Topology (Row 2) ══════════
y2 = 8.5
draw_box(ax, 1.0, y2, 8.0, 1.3,
         'Step 2: Network Topology (Attribute-Based Direct Mapping)\n\n'
         'Stage 3: Duplicate manhole ID resolution (pipe geometry proximity)\n'
         'Stage 4: Korean virtual sink individualization (per-pipe unique ID)\n'
         'Stage 5: Outfall identification (Korean name / elev < 13m / small removal)\n'
         'Stage 6: Junction attributes (invert = min connected pipe inverts)',
         C_PROC, C_BORDER_PR, fontsize=7, bold=True)

# Side box: validation
draw_box(ax, 0.2, 8.6, 0.7, 0.5, 'Topology\nValidation\n(4 checks)', '#F3E5F5', '#7B1FA2', fontsize=6)
ax.annotate('', xy=(0.9, 8.85), xytext=(1.0, 9.1),
            arrowprops=dict(arrowstyle='->', color='#7B1FA2', lw=1))

draw_arrow(ax, 5.0, y2, 5.0, y2 - 0.5)

# ══════════ STEP 3: Subcatchments (Row 3) ══════════
y3 = 6.6
draw_box(ax, 1.5, y3, 7.0, 1.2,
         'Step 3: Subcatchment Generation\n\n'
         '1. Voronoi polygons from junction XY coordinates\n'
         '2. Graph trace: each junction -> downstream outfall (DiGraph BFS)\n'
         '3. Merge Voronoi polygons sharing same outfall\n'
         '4. DEM slope sampling per subcatchment',
         C_PROC, C_BORDER_PR, fontsize=7, bold=True)

draw_arrow(ax, 5.0, y3, 5.0, y3 - 0.5)

# ══════════ STEP 4: .inp Assembly (Row 4) ══════════
y4 = 5.0
draw_box(ax, 1.5, y4, 7.0, 1.0,
         'Step 4: SWMM .inp File Assembly\n\n'
         'Stability fixes: short conduits (< 3m), extreme adverse slopes (> 2m)\n'
         'Multi-inlet outfall -> collector junction insertion\n'
         'TIMESERIES parsed from external .inp (rainfall only)',
         C_PROC, C_BORDER_PR, fontsize=7, bold=True)

draw_arrow(ax, 5.0, y4, 5.0, y4 - 0.5)

# ══════════ STEP 5: Simulation (Row 5) ══════════
y5 = 3.5
draw_box(ax, 2.5, y5, 5.0, 0.85,
         'Step 5: SWMM DYNWAVE Simulation\n'
         'pyswmm | Routing step: 1s | Variable step: 0.75',
         C_PROC, C_BORDER_PR, fontsize=7.5, bold=True)

draw_arrow(ax, 5.0, y5, 5.0, y5 - 0.5)

# ══════════ OUTPUT (Row 6) ══════════
y6 = 2.0
draw_box(ax, 1.0, y6, 2.5, 0.85,
         '.inp File\n(SWMM model)',
         C_OUTPUT, C_BORDER_OUT, fontsize=8, bold=True)
draw_box(ax, 4.0, y6, 2.5, 0.85,
         '.rpt Report\n(Summary stats)',
         C_OUTPUT, C_BORDER_OUT, fontsize=8, bold=True)
draw_box(ax, 7.0, y6, 2.5, 0.85,
         '.out Binary\n(Time series)',
         C_OUTPUT, C_BORDER_OUT, fontsize=8, bold=True)

# Arrows to outputs
draw_arrow(ax, 3.8, y5, 2.25, y6 + 0.85)
draw_arrow(ax, 5.0, y5, 5.25, y6 + 0.85)
draw_arrow(ax, 6.2, y5, 8.25, y6 + 0.85)

# ── Legend ──
legend_patches = [
    mpatches.Patch(facecolor=C_INPUT, edgecolor=C_BORDER_IN, label='Input Data'),
    mpatches.Patch(facecolor=C_PROC, edgecolor=C_BORDER_PR, label='Processing Step'),
    mpatches.Patch(facecolor=C_OUTPUT, edgecolor=C_BORDER_OUT, label='Output'),
]
ax.legend(handles=legend_patches, loc='lower center', ncol=3,
          fontsize=8, frameon=True, fancybox=True,
          bbox_to_anchor=(0.5, -0.01))

# ── Key method annotations (right side) ──
annot_x = 9.5
ax.text(annot_x, 9.2, 'sat_mhe/end_mhe\n-> FromNode/ToNode\n(exact attribute match)',
        fontsize=6, color='#B71C1C', ha='center', style='italic',
        bbox=dict(boxstyle='round,pad=0.3', facecolor='#FFEBEE', edgecolor='#EF9A9A'))

ax.text(annot_x, 7.2, 'No spatial proximity\nmatching for\npipe-node connection',
        fontsize=6, color='#1B5E20', ha='center', style='italic',
        bbox=dict(boxstyle='round,pad=0.3', facecolor='#E8F5E9', edgecolor='#A5D6A7'))

plt.tight_layout()
out_path = 'methodology_flowchart.png'
fig.savefig(out_path, dpi=300, bbox_inches='tight', facecolor='white')
print(f"Saved: {out_path}")
plt.close()

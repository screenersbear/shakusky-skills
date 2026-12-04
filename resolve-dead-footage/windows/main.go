// deadfootage (Windows build): finds unusable stretches in video files for the Resolve
// "Cut Bad Footage from Timeline" script. Same checks and settings as the Mac helper
// (analyzer/main.swift), but it reads video through FFmpeg, which ships next to it,
// because Windows has no AVFoundation. It also builds and runs on a Mac, for testing.
//
//	deadfootage analyze <job.tsv> <result.tsv> [--long]   (used by the Resolve script)
//	deadfootage scan <video>...                            (prints the measurements, for tuning)
//	deadfootage alert <message.txt>                        (shows the end-of-run summary)
//	deadfootage ask <message.txt> <answer.txt> [--yes]     (Yes / No / Cancel; --yes = Yes to start with)
package main

import (
	"bufio"
	"bytes"
	"fmt"
	"io"
	"math"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"sort"
	"strconv"
	"strings"
	"sync"
)

const cacheVersion = "w2"

// Frame sizes the measurements are taken at (16:9; other shapes get squeezed, which is fine for these checks).
const (
	W, H   = 640, 360 // brightness and sharpness
	MW, MH = 160, 90  // how much changed since the last sample
	SW, SH = 64, 36   // camera movement
)

func toolDir() string {
	dir, err := os.UserConfigDir()
	if err != nil {
		dir = "."
	}
	return filepath.Join(dir, "Dead Footage Tools")
}

func cacheDir() string {
	dir, err := os.UserCacheDir()
	if err != nil {
		dir = os.TempDir()
	}
	return filepath.Join(dir, "Dead Footage Tools")
}

// MARK: Settings

type Settings struct {
	samplesPerSecond                 float64
	blackLevel, blackFraction        float64
	blackMinSeconds                  float64
	whiteLevel, whiteFraction        float64
	whiteMinSeconds                  float64
	blurRelative, blurAbsolute       float64
	blurMinSeconds                   float64
	shakeSpeed, shakeJerk            float64
	shakeMinSeconds                  float64
	staticChange, staticDullSeconds  float64
	staticAnySeconds, dullContrast   float64
	edgeMinSeconds, shortClipSeconds float64
	minGoodSeconds, mergeGapSeconds  float64
}

func defaultSettings() Settings {
	return Settings{
		samplesPerSecond: 8,
		blackLevel:       28, blackFraction: 0.97, blackMinSeconds: 0.5,
		whiteLevel: 250, whiteFraction: 0.80, whiteMinSeconds: 1.0,
		blurRelative: 0, blurAbsolute: 150, blurMinSeconds: 1.0,
		shakeSpeed: 0.9, shakeJerk: 0.9, shakeMinSeconds: 0.75,
		staticChange: 1.2, staticDullSeconds: 5, staticAnySeconds: 120, dullContrast: 10,
		edgeMinSeconds: 0.125, shortClipSeconds: 1.5,
		minGoodSeconds: 1.0, mergeGapSeconds: 0.5,
	}
}

func loadSettings() Settings {
	s := defaultSettings()
	data, err := os.ReadFile(filepath.Join(toolDir(), "settings.txt"))
	if err != nil {
		return s
	}
	fields := map[string]*float64{
		"samples_per_second": &s.samplesPerSecond,
		"black_level":        &s.blackLevel, "black_fraction": &s.blackFraction, "black_min_seconds": &s.blackMinSeconds,
		"white_level": &s.whiteLevel, "white_fraction": &s.whiteFraction, "white_min_seconds": &s.whiteMinSeconds,
		"blur_relative": &s.blurRelative, "blur_absolute": &s.blurAbsolute, "blur_min_seconds": &s.blurMinSeconds,
		"shake_speed": &s.shakeSpeed, "shake_jerk": &s.shakeJerk, "shake_min_seconds": &s.shakeMinSeconds,
		"static_change": &s.staticChange, "static_dull_seconds": &s.staticDullSeconds,
		"static_any_seconds": &s.staticAnySeconds, "dull_contrast": &s.dullContrast,
		"edge_min_seconds": &s.edgeMinSeconds, "short_clip_seconds": &s.shortClipSeconds,
		"min_good_seconds": &s.minGoodSeconds, "merge_gap_seconds": &s.mergeGapSeconds,
	}
	for _, raw := range strings.Split(strings.ReplaceAll(string(data), "\r", ""), "\n") {
		line := strings.SplitN(raw, "#", 2)[0]
		kv := strings.SplitN(line, "=", 2)
		if len(kv) != 2 {
			continue
		}
		v, err := strconv.ParseFloat(strings.TrimSpace(kv[1]), 64)
		if p, ok := fields[strings.TrimSpace(kv[0])]; ok && err == nil {
			*p = v
		}
	}
	s.samplesPerSecond = math.Max(2, math.Min(24, s.samplesPerSecond))
	return s
}

// MARK: Measuring

type Sample struct {
	t            float64
	mean, std    float64 // brightness 0-255 and its spread
	dark, bright float64 // share of the frame that is near black / near white
	sharp        float64 // fine detail in the sharpest parts of the frame (blur makes this drop)
	dx, dy       float64 // camera movement since the last sample, in SW x SH pixels
	change       float64 // average pixel change since the last sample (-1 = no previous sample)
}

type Features struct {
	duration, fps float64
	samples       []Sample
}

func shrink(img []float64, w, h, ow, oh int) []float64 {
	out := make([]float64, ow*oh)
	for oy := 0; oy < oh; oy++ {
		y0, y1 := oy*h/oh, (oy+1)*h/oh
		for ox := 0; ox < ow; ox++ {
			x0, x1 := ox*w/ow, (ox+1)*w/ow
			sum := 0.0
			for y := y0; y < y1; y++ {
				for x := x0; x < x1; x++ {
					sum += img[y*w+x]
				}
			}
			out[oy*ow+ox] = sum / float64((y1-y0)*(x1-x0))
		}
	}
	return out
}

// FFmpeg's downscale reads about 21% sharper than Apple's (measured on the same frames of Fuji
// footage), so detail is scaled to match and blur_absolute means the same on both platforms.
const sharpnessScale = 0.83

// Fine detail of the three sharpest tiles in a 16 x 8 grid. Using the sharpest parts rather than
// the whole frame keeps shallow-focus shots (sharp face, soft background) from reading as blurry.
func sharpness(img []float64, w, h int) float64 {
	tiles := make([]float64, 0, 128)
	for ty := 0; ty < 8; ty++ {
		for tx := 0; tx < 16; tx++ {
			x0, x1 := max(1, tx*w/16), min(w-1, (tx+1)*w/16)
			y0, y1 := max(1, ty*h/8), min(h-1, (ty+1)*h/8)
			sum, sum2, n := 0.0, 0.0, 0.0
			for y := y0; y < y1; y++ {
				for x := x0; x < x1; x++ {
					i := y*w + x
					l := 4*img[i] - img[i-1] - img[i+1] - img[i-w] - img[i+w]
					sum += l
					sum2 += l * l
					n++
				}
			}
			tiles = append(tiles, sum2/n-(sum/n)*(sum/n))
		}
	}
	sort.Sort(sort.Reverse(sort.Float64Slice(tiles)))
	return sharpnessScale * (tiles[0] + tiles[1] + tiles[2]) / 3
}

// Finds the shift that best lines up the previous frame with this one.
func cameraShift(prev, cur []float64) (float64, float64) {
	const rx, ry = 14, 9
	best, bx, by, still := math.MaxFloat64, 0, 0, 0.0
	for sy := -ry; sy <= ry; sy++ {
		for sx := -rx; sx <= rx; sx++ {
			sad := 0.0
			for y := ry; y < SH-ry; y++ {
				c, p := y*SW, (y+sy)*SW+sx
				for x := rx; x < SW-rx; x++ {
					sad += math.Abs(cur[c+x] - prev[p+x])
				}
			}
			if sx == 0 && sy == 0 {
				still = sad
			}
			// Slight preference for no movement so flat, featureless frames don't read as moving.
			cost := sad * (1 + 0.002*float64(abs(sx)+abs(sy)))
			if cost < best {
				best, bx, by = cost, sx, sy
			}
		}
	}
	// A shift that barely beats standing still is just noise being matched (flat walls,
	// floors, lens cap), so count it as no movement.
	if best > 0.85*still {
		return 0, 0
	}
	return float64(bx), float64(by)
}

func abs(v int) int {
	if v < 0 {
		return -v
	}
	return v
}

func ffmpegPath() string {
	name := "ffmpeg"
	if isWindows {
		name = "ffmpeg.exe"
	}
	if exe, err := os.Executable(); err == nil {
		if p := filepath.Join(filepath.Dir(exe), name); fileExists(p) {
			return p
		}
	}
	if p, err := exec.LookPath(name); err == nil {
		return p
	}
	return name
}

var (
	durationRe = regexp.MustCompile(`Duration: (\d+):(\d+):(\d+(?:\.\d+)?)`)
	fpsRe      = regexp.MustCompile(`Video:.*?, (\d+(?:\.\d+)?) fps`)
)

func measure(path string, st Settings, progress func(float64)) (Features, error) {
	vf := fmt.Sprintf("fps=%g,scale=%d:%d:flags=area:out_range=full,format=gray", st.samplesPerSecond, W, H)
	// Plain multi-core decoding: GPU decoding has to copy every full-size frame back, which
	// measured about 3x slower than this for 4K clips.
	cmd := exec.Command(ffmpegPath(), "-hide_banner", "-nostdin", "-i", path,
		"-an", "-sn", "-dn", "-vf", vf, "-f", "rawvideo", "-pix_fmt", "gray", "-")
	hideWindow(cmd)
	stdout, err := cmd.StdoutPipe()
	if err != nil {
		return Features{}, err
	}
	stderr, err := cmd.StderrPipe()
	if err != nil {
		return Features{}, err
	}
	if err := cmd.Start(); err != nil {
		return Features{}, fmt.Errorf("can't start FFmpeg (%v)", err)
	}

	// FFmpeg reports the clip's length and frame rate on stderr before any frames arrive.
	var mu sync.Mutex
	var log bytes.Buffer
	duration, fps := 0.0, 0.0
	done := make(chan struct{})
	go func() {
		sc := bufio.NewScanner(stderr)
		sc.Buffer(make([]byte, 64*1024), 1024*1024)
		for sc.Scan() {
			line := sc.Text()
			mu.Lock()
			if m := durationRe.FindStringSubmatch(line); m != nil && duration == 0 {
				h, _ := strconv.ParseFloat(m[1], 64)
				mi, _ := strconv.ParseFloat(m[2], 64)
				s, _ := strconv.ParseFloat(m[3], 64)
				duration = h*3600 + mi*60 + s
			}
			if m := fpsRe.FindStringSubmatch(line); m != nil && fps == 0 {
				fps, _ = strconv.ParseFloat(m[1], 64)
			}
			if log.Len() < 64*1024 {
				log.WriteString(line + "\n")
			}
			mu.Unlock()
		}
		close(done)
	}()

	frame := make([]byte, W*H)
	y := make([]float64, W*H)
	reader := bufio.NewReaderSize(stdout, 4*W*H)
	var samples []Sample
	var prevMid, prevSmall []float64
	for i := 0; ; i++ {
		if _, err := io.ReadFull(reader, frame); err != nil {
			break
		}
		t := float64(i) / st.samplesPerSecond
		sum, sum2, dark, bright := 0.0, 0.0, 0.0, 0.0
		for k, b := range frame {
			v := float64(b)
			y[k] = v
			sum += v
			sum2 += v * v
			if v < st.blackLevel {
				dark++
			}
			if v >= st.whiteLevel {
				bright++
			}
		}
		n := float64(len(frame))
		mean := sum / n
		mid, small := shrink(y, W, H, MW, MH), shrink(y, W, H, SW, SH)
		s := Sample{t: t, mean: mean, std: math.Sqrt(math.Max(0, sum2/n-mean*mean)),
			dark: dark / n, bright: bright / n, sharp: sharpness(y, W, H), change: -1}
		if prevMid != nil {
			c := 0.0
			for k := range mid {
				c += math.Abs(mid[k] - prevMid[k])
			}
			s.change = c / float64(len(mid))
			s.dx, s.dy = cameraShift(prevSmall, small)
		}
		prevMid, prevSmall = mid, small
		samples = append(samples, s)
		mu.Lock()
		d := duration
		mu.Unlock()
		if d > 0 {
			progress(math.Min(1, t/d))
		}
	}
	io.Copy(io.Discard, reader)
	<-done
	cmd.Wait()
	mu.Lock()
	defer mu.Unlock()
	if len(samples) == 0 {
		lines := strings.Split(strings.TrimSpace(log.String()), "\n")
		return Features{}, fmt.Errorf("no frames could be read (%s)", lines[len(lines)-1])
	}
	if duration == 0 {
		duration = float64(len(samples)) / st.samplesPerSecond
	}
	return Features{duration: duration, fps: fps, samples: samples}, nil
}

// MARK: Cache (so re-running after a settings change is instant)

func cacheFile(path string, st Settings) string {
	info, err := os.Stat(path)
	if err != nil {
		return ""
	}
	key := fmt.Sprintf("%s|%s|%d|%d|%g|%g|%g", cacheVersion, path, info.Size(), info.ModTime().Unix(),
		st.samplesPerSecond, st.blackLevel, st.whiteLevel)
	hash := uint64(0xcbf29ce484222325)
	for _, b := range []byte(key) {
		hash = (hash ^ uint64(b)) * 0x100000001b3
	}
	return filepath.Join(cacheDir(), fmt.Sprintf("%016x.tsv", hash))
}

func loadCached(file string) (Features, bool) {
	data, err := os.ReadFile(file)
	if err != nil {
		return Features{}, false
	}
	lines := strings.Split(strings.TrimSpace(string(data)), "\n")
	head := strings.Split(lines[0], "\t")
	if len(head) < 2 {
		return Features{}, false
	}
	f := Features{}
	f.duration, _ = strconv.ParseFloat(head[0], 64)
	f.fps, _ = strconv.ParseFloat(head[1], 64)
	for _, line := range lines[1:] {
		parts := strings.Split(line, "\t")
		if len(parts) != 9 {
			return Features{}, false
		}
		v := make([]float64, 9)
		for i, p := range parts {
			v[i], _ = strconv.ParseFloat(p, 64)
		}
		f.samples = append(f.samples, Sample{t: v[0], mean: v[1], std: v[2], dark: v[3], bright: v[4],
			sharp: v[5], dx: v[6], dy: v[7], change: v[8]})
	}
	return f, true
}

func saveCached(f Features, file string) {
	os.MkdirAll(filepath.Dir(file), 0o755)
	var b strings.Builder
	fmt.Fprintf(&b, "%g\t%g\t\n", f.duration, f.fps)
	for _, s := range f.samples {
		fmt.Fprintf(&b, "%.4f\t%.2f\t%.2f\t%.4f\t%.4f\t%.2f\t%.0f\t%.0f\t%.3f\n",
			s.t, s.mean, s.std, s.dark, s.bright, s.sharp, s.dx, s.dy, s.change)
	}
	os.WriteFile(file, []byte(b.String()), 0o644)
}

func features(path string, st Settings, progress func(float64)) (Features, error) {
	file := cacheFile(path, st)
	if file != "" {
		if f, ok := loadCached(file); ok {
			return f, nil
		}
	}
	f, err := measure(path, st, progress)
	if err == nil && file != "" {
		saveCached(f, file)
	}
	return f, err
}

// MARK: Deciding what's bad

type Segment struct {
	start, end float64
	reasons    []string
}

func secondsText(s float64) string {
	if s >= 60 {
		return fmt.Sprintf("%dm%02ds", int(s)/60, int(s)%60)
	}
	return fmt.Sprintf("%.0fs", s)
}

type span struct{ lo, hi int }

// Runs of consecutive true values, as sample index ranges.
func runs(flags []bool) []span {
	var out []span
	start := -1
	for i, f := range flags {
		if f && start < 0 {
			start = i
		}
		if !f && start >= 0 {
			out = append(out, span{start, i - 1})
			start = -1
		}
	}
	if start >= 0 {
		out = append(out, span{start, len(flags) - 1})
	}
	return out
}

// Fills short false gaps between true values (so a stretch reads as one run).
func bridge(flags []bool, maxGap int) []bool {
	out := append([]bool(nil), flags...)
	last := -1
	for i, f := range flags {
		if !f {
			continue
		}
		if last >= 0 && i-last-1 <= maxGap {
			for j := last + 1; j < i; j++ {
				out[j] = true
			}
		}
		last = i
	}
	return out
}

func percentile(values []float64, p float64) float64 {
	if len(values) == 0 {
		return 0
	}
	sorted := append([]float64(nil), values...)
	sort.Float64s(sorted)
	return sorted[min(len(sorted)-1, int(float64(len(sorted)-1)*p))]
}

func addReasons(seg *Segment, reasons []string) {
	for _, r := range reasons {
		found := false
		for _, have := range seg.reasons {
			found = found || have == r
		}
		if !found {
			seg.reasons = append(seg.reasons, r)
		}
	}
}

// keepStill gets the chance to keep a still stretch that would otherwise be cut, told whether the
// frame is featureless (floor, wall, inside a bag); it returns true to keep it.
func findBad(f Features, st Settings, keepStill func(start, end float64, featureless bool) bool) []Segment {
	s, n := f.samples, len(f.samples)
	dt := 1 / st.samplesPerSecond
	spanOf := func(r span) (float64, float64) {
		return s[r.lo].t, math.Min(f.duration, s[r.hi].t+dt)
	}
	samplesFor := func(secs float64) int { return max(1, int(math.Round(secs*st.samplesPerSecond))) }

	black, white := make([]bool, n), make([]bool, n)
	speed, jerk := make([]float64, n), make([]float64, n)
	for i := range s {
		black[i] = s[i].dark >= st.blackFraction
		white[i] = s[i].bright >= st.whiteFraction
		speed[i] = math.Hypot(s[i].dx/SW, s[i].dy/SH) / dt
		if i > 0 {
			jerk[i] = math.Hypot((s[i].dx-s[i-1].dx)/SW, (s[i].dy-s[i-1].dy)/SH) / dt
		}
	}
	shakyRaw := make([]bool, n)
	for i := range s {
		shakyRaw[i] = !black[i] && !white[i] && speed[i] >= st.shakeSpeed && jerk[i] >= st.shakeJerk
	}
	shaky := bridge(shakyRaw, samplesFor(0.5))

	var usable []float64
	for i := range s {
		if !black[i] && !white[i] && !shaky[i] {
			usable = append(usable, s[i].sharp)
		}
	}
	blurLine := math.Max(st.blurAbsolute, st.blurRelative*percentile(usable, 0.9))
	soft, moving, still := make([]bool, n), make([]bool, n), make([]bool, n)
	for i := range s {
		soft[i] = !black[i] && !white[i] && !shaky[i] && s[i].sharp < blurLine
		moving[i] = soft[i] && speed[i] >= 0.6
		still[i] = s[i].change >= 0 && s[i].change < st.staticChange && speed[i] < 0.05
	}
	blurry := bridge(soft, samplesFor(0.25))

	if f.duration < st.shortClipSeconds {
		return []Segment{{0, f.duration, []string{"too short (accidental recording)"}}}
	}
	var found []Segment
	add := func(flags []bool, minSeconds float64, reason func(span, float64) string) {
		for _, r := range runs(flags) {
			a, b := spanOf(r)
			// Fumbles right at the start or end of a clip are short, so those get a lower bar.
			atEdge := a <= st.minGoodSeconds || b >= f.duration-st.minGoodSeconds
			needed := minSeconds
			if atEdge {
				needed = math.Min(minSeconds, st.edgeMinSeconds)
			}
			if b-a+0.001 >= needed {
				if why := reason(r, b-a); why != "" {
					found = append(found, Segment{a, b, []string{why}})
				}
			}
		}
	}
	add(black, st.blackMinSeconds, func(span, float64) string { return "black / lens cap" })
	add(white, st.whiteMinSeconds, func(span, float64) string { return "blown out" })
	add(shaky, st.shakeMinSeconds, func(span, float64) string { return "shaky / camera moving" })
	add(blurry, st.blurMinSeconds, func(r span, _ float64) string {
		movingCount, softCount := 0, 0
		for i := r.lo; i <= r.hi; i++ {
			if moving[i] {
				movingCount++
			}
			if soft[i] {
				softCount++
			}
		}
		if movingCount*2 >= softCount {
			return "camera moving (motion blur)"
		}
		return "blurry / out of focus"
	})
	add(still, math.Min(st.staticDullSeconds, st.staticAnySeconds), func(r span, length float64) string {
		// Dull = nothing to look at (featureless, blurry or black). Dark alone doesn't count: night shots are dark.
		dull := 0
		for i := r.lo; i <= r.hi; i++ {
			if s[i].std < st.dullContrast || blurry[i] || black[i] {
				dull++
			}
		}
		featureless := float64(dull) >= 0.6*float64(r.hi-r.lo+1) && length >= st.staticDullSeconds
		why := ""
		if featureless {
			why = "camera left rolling"
		} else if length >= st.staticAnySeconds {
			why = "no movement for " + secondsText(length)
		}
		if why != "" && keepStill != nil {
			if a, b := spanOf(r); keepStill(a, b, featureless) {
				return ""
			}
		}
		return why
	})

	// Merge overlapping or nearly touching bad stretches.
	sort.SliceStable(found, func(i, j int) bool { return found[i].start < found[j].start })
	var merged []Segment
	for _, seg := range found {
		if len(merged) > 0 && seg.start <= merged[len(merged)-1].end+st.mergeGapSeconds {
			last := &merged[len(merged)-1]
			last.end = math.Max(last.end, seg.end)
			addReasons(last, seg.reasons)
		} else {
			merged = append(merged, seg)
		}
	}
	// Good slivers too short to use get cut along with the bad stretch next to them.
	var result []Segment
	for i, seg := range merged {
		prevEnd := 0.0
		if len(result) > 0 {
			prevEnd = result[len(result)-1].end
		}
		if seg.start-prevEnd < st.minGoodSeconds {
			if len(result) > 0 {
				last := &result[len(result)-1]
				last.end = seg.end
				addReasons(last, seg.reasons)
				continue
			}
			seg.start = 0
		}
		if i == len(merged)-1 && f.duration-seg.end < st.minGoodSeconds {
			seg.end = f.duration
		}
		result = append(result, seg)
	}
	if len(result) > 0 {
		last := &result[len(result)-1]
		if last.end < f.duration && f.duration-last.end < st.minGoodSeconds {
			last.end = f.duration
		}
	}
	return result
}

// MARK: Commands

func fileExists(p string) bool {
	_, err := os.Stat(p)
	return err == nil
}

// expectLong (the "long clips" answer) keeps still shots that aren't featureless, however long.
// Unlike the Mac version, this one can't tell whether someone is in shot or talking.
func analyze(jobPath, resultPath string, expectLong bool) {
	st := loadSettings()
	data, err := os.ReadFile(jobPath)
	if err != nil {
		fmt.Fprintf(os.Stderr, "can't read %s\n", jobPath)
		os.Exit(1)
	}
	type job struct{ id, path string }
	var jobs []job
	for _, line := range strings.Split(strings.ReplaceAll(string(data), "\r", ""), "\n") {
		if p := strings.SplitN(line, "\t", 2); len(p) == 2 {
			jobs = append(jobs, job{p[0], p[1]})
		}
	}
	fmt.Println("Cut Bad Footage: checking your clips. Close this window to cancel.")
	fmt.Println()
	var out strings.Builder
	for index, j := range jobs {
		name := filepath.Base(j.path)
		bar := func(part float64) {
			total := (float64(index) + part) / float64(len(jobs))
			filled := int(total * 30)
			fmt.Printf("\rClip %d of %d  [%s%s] %3.0f%%  %-40.40s", index+1, len(jobs),
				strings.Repeat("#", filled), strings.Repeat(".", 30-filled), total*100, name)
		}
		bar(0)
		if !fileExists(j.path) {
			fmt.Fprintf(&out, "%s\tERROR\tfile not found (is the drive plugged in?)\n", j.id)
			continue
		}
		f, err := features(j.path, st, bar)
		if err != nil {
			msg := strings.Join(strings.Fields(err.Error()), " ")
			fmt.Fprintf(&out, "%s\tERROR\t%s\n", j.id, msg)
			continue
		}
		fmt.Fprintf(&out, "%s\tOK\t%g\t%g\n", j.id, f.duration, f.fps)
		var kept []Segment
		bad := findBad(f, st, func(a, b float64, featureless bool) bool {
			if expectLong && !featureless {
				kept = append(kept, Segment{a, b, []string{"long clips expected"}})
				return true
			}
			return false
		})
		for _, seg := range bad {
			fmt.Fprintf(&out, "%s\tBAD\t%g\t%g\t%s\n", j.id, seg.start, seg.end, strings.Join(seg.reasons, " + "))
		}
		for _, seg := range kept {
			fmt.Fprintf(&out, "%s\tKEPT\t%g\t%g\t%s\n", j.id, seg.start, seg.end, seg.reasons[0])
		}
	}
	fmt.Println()
	if err := os.WriteFile(resultPath, []byte(out.String()), 0o644); err != nil {
		fmt.Fprintf(os.Stderr, "can't write %s\n", resultPath)
		os.Exit(1)
	}
}

func scan(paths []string) {
	st := loadSettings()
	for _, path := range paths {
		fmt.Println("== " + filepath.Base(path))
		f, err := features(path, st, func(float64) {})
		if err != nil {
			fmt.Println("-> ERROR", err)
			continue
		}
		fmt.Printf("duration %.2fs  fps %.3f  samples %d\n", f.duration, f.fps, len(f.samples))
		fmt.Println("    t   mean   std  dark bright  sharp  dx  dy change")
		for _, s := range f.samples {
			fmt.Printf("%5.2f %6.1f %5.1f %5.2f %5.2f %6.1f %3.0f %3.0f %6.2f\n",
				s.t, s.mean, s.std, s.dark, s.bright, s.sharp, s.dx, s.dy, s.change)
		}
		bad := findBad(f, st, nil)
		if len(bad) == 0 {
			fmt.Println("-> all good")
		}
		for _, seg := range bad {
			fmt.Printf("-> BAD %.2f-%.2f  %s\n", seg.start, seg.end, strings.Join(seg.reasons, " + "))
		}
	}
}

func main() {
	args := os.Args
	cmd := ""
	if len(args) > 1 {
		cmd = args[1]
	}
	switch {
	case cmd == "analyze" && len(args) >= 4:
		openConsole("Cut Bad Footage")
		analyze(args[2], args[3], len(args) >= 5 && args[4] == "--long")
	case cmd == "scan" && len(args) >= 3:
		openConsole("Cut Bad Footage")
		scan(args[2:])
	case cmd == "alert" && len(args) >= 3:
		message, err := os.ReadFile(args[2])
		if err != nil {
			message = []byte("Done.")
		}
		alert("Cut Bad Footage", strings.ReplaceAll(string(message), "\r", ""))
	case cmd == "ask" && len(args) >= 4:
		message, err := os.ReadFile(args[2])
		if err != nil {
			os.Exit(1)
		}
		answer := ask("Cut Bad Footage", strings.ReplaceAll(string(message), "\r", ""), len(args) >= 5 && args[4] == "--yes")
		os.WriteFile(args[3], []byte(answer+"\n"), 0o644)
	default:
		openConsole("Cut Bad Footage")
		fmt.Println("usage: deadfootage analyze <job.tsv> <result.tsv> [--long] | scan <video>... | alert <message.txt>" +
			" | ask <message.txt> <answer.txt> [--yes]")
		os.Exit(1)
	}
}

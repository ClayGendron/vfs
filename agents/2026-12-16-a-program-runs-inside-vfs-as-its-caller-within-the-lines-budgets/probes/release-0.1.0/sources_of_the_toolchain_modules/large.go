package main

import (
	"archive/zip"
	"bytes"
	"compress/gzip"
	"encoding/csv"
	"encoding/json"
	"fmt"
	"image"
	"image/jpeg"
	"image/png"
	"math/big"
	"os"
	"regexp"
	"text/template"
)

// A tool that links the large parts of Go's library: archives, images, JSON, CSV, regular expressions and templates.
func main() {
	var out bytes.Buffer
	_ = png.Encode(&out, image.NewRGBA(image.Rect(0, 0, 4, 4)))
	_ = jpeg.Encode(&out, image.NewRGBA(image.Rect(0, 0, 4, 4)), nil)
	z := gzip.NewWriter(&out)
	_, _ = z.Write([]byte("x"))
	_ = zip.NewWriter(&out).Close()
	rows, _ := csv.NewReader(bytes.NewBufferString("a,1\nb,2\n")).ReadAll()
	text, _ := json.Marshal(rows)
	_ = template.Must(template.New("t").Parse("{{len .}} rows\n")).Execute(os.Stdout, rows)
	fmt.Println(string(text), regexp.MustCompile(`(\w),(\d)`).FindString("a,1"), new(big.Int).Exp(big.NewInt(3), big.NewInt(90), nil))
}

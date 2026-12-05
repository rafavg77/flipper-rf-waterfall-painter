let spi = require("spi");
function wreg(a, v) { spi.writeRead([a, v], 50); }
function strobe(s) { spi.writeRead([s], 50); }
let f2 = [16,16,16,16,16,16,16,16,16,16,16];
let f1 = [175,175,175,175,175,175,175,176,176,176,176];
let f0 = [100,122,145,168,190,213,236,3,25,48,71];
strobe(0x30);
delay(10);
wreg(0x0B, 0x06); wreg(0x0C, 0x00);
wreg(0x12, 0x30); wreg(0x08, 0x32);
wreg(0x17, 0x00); wreg(0x18, 0x08);
wreg(0x22, 0x10);
wreg(0x23, 0xE9); wreg(0x24, 0x2A); wreg(0x25, 0x00); wreg(0x26, 0x1F);
wreg(0x2C, 0x81); wreg(0x2D, 0x35); wreg(0x2E, 0x09);
wreg(0x3E, 0x34);
spi.writeRead([0x4D, 16, 175, 213], 50);
strobe(0x33);
delay(10);
function drawRow(cols, reps, dly) {
  let n = cols.length;
  if (n === 0) { strobe(0x36); delay(600); return; }
  for (let p = 0; p < reps; p++) {
    for (let i = 0; i < n; i++) {
      let c = cols[i];
      spi.writeRead([0x4D, f2[c], f1[c], f0[c]], 50);
      strobe(0x35);
      if (dly > 0) delay(dly);
      strobe(0x36);
    }
  }
}
print("PAINT_START");
drawRow([3,4,6,7], 33, 1);
drawRow([0,2,8,10], 33, 1);
drawRow([0,2,3,4,5,6,7,8,10], 14, 1);
drawRow([0,1,2,3,4,5,6,7,8,9,10], 16, 0);
drawRow([1,2,4,5,6,8,9], 19, 1);
drawRow([2,3,4,5,6,7,8], 19, 1);
drawRow([3,7], 65, 1);
drawRow([2,8], 65, 1);
strobe(0x36);
strobe(0x39);
print("PAINT_DONE");

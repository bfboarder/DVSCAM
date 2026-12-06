// Lens extender for an M12 lens on an OV5640 module with a short M12 holder
// The extender slides over the round lens barrel; at the top the lens cuts its own thread in the plastic.
// Sizes in mm. Adjust after measuring / after printing the fit test rings.

barrel_d   = 14.1;  // outside of the round lens barrel + ~0.3 mm clearance
skirt_h    = 5.0;   // how far the extender slides over the lens barrel
lens_bore  = 12.0;  // bore in which the M12 lens cuts its thread (12.1 if 12.0 is too tight)
bore_h     = 9.0;   // length of the lens bore = focusing range
wall       = 1.8;   // wall thickness

$fn = 128;

difference() {
    cylinder(d = barrel_d + 2 * wall, h = skirt_h + bore_h);
    translate([0, 0, -0.01]) cylinder(d = barrel_d, h = skirt_h + 0.01);   // over the lens barrel
    translate([0, 0, skirt_h - 0.01]) cylinder(d = lens_bore, h = bore_h + 0.02);  // for the lens
}

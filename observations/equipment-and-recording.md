# When the controller got in the way

**Abstract.** The original teleoperation command worked, but sometimes the follower barely moved in the controller. I wanted granular control over when it went without having to come back to the chat window before every attempt.

## Elbow

I could move the leader, see about a centimeter of movement from the follower, and then it would just stay there. I wondered if I had to recalibrate the elbow. The controller seemed to expect perfect synchronization.

The early messages included gaps of 3.23, 3.20 for 0.37 seconds and 4.08 for 0.37 seconds. The [saved pause](../software/last-pause.txt) records the last one. Later there was a separate startup check on the elbow range. These were development problems before scoring.

## Wrist

The wrist shot upward when I reached the minimum on the leader. Only the wrist moved. That happened in the original LeRobot command too. When I first calibrated I had started from home because I didn’t have the diagram I had later.

I don’t think I moved the gripper on purpose during the second diagnostic recording. Seeing 2,047 ticks the whole time didn’t establish that the gripper was stuck. The wrist problem disappeared after recalibration.

## Camera

Every couple of seconds part of the image would be replaced for a flash. It was different and hard to describe. Test 3 looked promising. I needed recording and video to start together so I wouldn’t have to move and rename a file by hand every time.

The chosen mode was YUY2 at 640 × 480 with 30 fps requested. The mode test actually delivered 22.65 fps. Later recordings got dark. Timing files preserve the difference between playback frames and new camera images.

## After T36

I could visually confirm the gripper was back at home but the program kept asking me to type CONNECT and then CHECK. The display read 4.68 with a maximum of 4.48. The extra allowance applied only at an inspected restart. T36 stayed scored and T37 was the next trial.
